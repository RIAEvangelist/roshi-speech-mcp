"""Local trigger daemon: HTTPS/HTTP API at https://roshi.speech.local (including OpenAI /v1/audio/speech), drop-folder inbox watcher, and shared warm playback queue."""

from __future__ import annotations

import base64
import io
import json
import mimetypes
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
import wave
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from .audio_out import prepend_chime, save_audio_file
from .chimes import synthesize_chime
from .config import ConfigStore, VoiceProfile, _atomic_write_json, get_inbox_dir
from .desktop_app import (
    SERVICE_WORKER_JS,
    build_manifest_json,
    dismiss_app_install_prompt,
    get_app_status,
    install_local_desktop_app,
    open_dashboard_window,
)
from .engines import SpeechService
from .hosting import (
    get_effective_bearer_token,
    get_hosting_info,
    handle_hosting_action,
    is_loopback_request,
    load_hosting_config,
    reveal_bearer_token,
    set_hosting_mode,
    verify_bearer_token,
)
from .roshi_ecosystem import SPEECH_DAEMON_URL, get_local_opener, request_model_manager_reclaim
from .runtime import MissingDependenciesError, ensure_dependencies, pull_qwen_model
from .studio_ui import SPEECH_DASHBOARD_HTML

_ASSETS_DIR = Path(__file__).resolve().parent.parent / "assets"


def _daemon_candidate_urls(host: str, port: int, endpoint: str) -> list[str]:
    """Prefer canonical https://roshi.speech.local for standard default port, with silent loopback fallback."""
    if port == 8765 and host in ("127.0.0.1", "localhost", "::1"):
        return [f"{SPEECH_DAEMON_URL}{endpoint}", f"http://{host}:{port}{endpoint}"]
    return [f"http://{host}:{port}{endpoint}"]


def _read_daemon_info(config: ConfigStore) -> dict[str, Any] | None:
    if not config.daemon_info_path.exists():
        return None
    try:
        data = json.loads(config.daemon_info_path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def daemon_health(config: ConfigStore | None = None, *, timeout: float = 0.75) -> dict[str, Any] | None:
    """Ping the running local speech daemon if reachable; return health dict or None."""
    cfg = config or ConfigStore()
    info = _read_daemon_info(cfg)
    settings = cfg.load_settings()
    host = (info or {}).get("host") or settings.daemon_host or "127.0.0.1"
    port = int((info or {}).get("port") or settings.daemon_port or 8765)
    opener = get_local_opener()
    for url in _daemon_candidate_urls(host, port, "/health"):
        try:
            with opener.open(url, timeout=timeout) as resp:
                if resp.status == 200:
                    data = json.loads(resp.read().decode("utf-8"))
                    data["url"] = SPEECH_DAEMON_URL
                    data.setdefault("local_hostname", "roshi.speech.local")
                    return data
        except Exception:
            continue
    return None


def try_dispatch_to_daemon(
    endpoint: str,
    payload: dict[str, Any],
    *,
    config: ConfigStore | None = None,
    timeout: float = 15.0,
) -> dict[str, Any] | None:
    """Forward a JSON request to the warm running daemon if alive; return None if daemon is offline."""
    cfg = config or ConfigStore()
    info = _read_daemon_info(cfg)
    settings = cfg.load_settings()
    host = (info or {}).get("host") or settings.daemon_host or "127.0.0.1"
    port = int((info or {}).get("port") or settings.daemon_port or 8765)
    token = (info or {}).get("token") or settings.daemon_token or ""
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    opener = get_local_opener()
    for url in _daemon_candidate_urls(host, port, endpoint):
        req = urllib.request.Request(url, data=body, headers=headers, method="POST")
        try:
            with opener.open(req, timeout=timeout) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                if isinstance(data, dict):
                    data["via_daemon"] = True
                return data
        except (urllib.error.URLError, TimeoutError, ConnectionError, OSError):
            continue
    return None


def start_daemon_background(
    *,
    host: str | None = None,
    port: int | None = None,
    watch_dir: str | None = None,
    require_auth: bool = False,
    config: ConfigStore | None = None,
) -> dict[str, Any]:
    """Start the local speech trigger daemon as a detached background process."""
    cfg = config or ConfigStore()
    existing = daemon_health(cfg)
    if existing is not None:
        return {"status": "already_running", "daemon": existing}

    settings = cfg.load_settings()
    eff_host = host or settings.daemon_host or "127.0.0.1"
    eff_port = int(port or settings.daemon_port or 8765)
    eff_watch = watch_dir or str(get_inbox_dir())

    env = dict(os.environ)
    repo_root = str(Path(__file__).resolve().parent.parent)
    existing_pp = env.get("PYTHONPATH", "")
    if repo_root not in existing_pp.split(os.pathsep):
        env["PYTHONPATH"] = repo_root + (os.pathsep + existing_pp if existing_pp else "")

    launch_py = sys.executable
    try:
        from .process_identity import ensure_branded_launcher

        venv_dir = Path(sys.executable).resolve().parent.parent
        if not (venv_dir / "pyvenv.cfg").exists():
            cand = Path.home() / ".cache" / "roshi-speech-mcp" / "venv"
            if (cand / "pyvenv.cfg").exists():
                venv_dir = cand
        logo_png = Path(repo_root) / "assets" / "logo.png"
        branded_exe, extra_env = ensure_branded_launcher(
            plugin_id="roshi-speech-mcp",
            display_name="Roshi's Speech MCP",
            venv_dir=venv_dir,
            logo_png_path=logo_png if logo_png.exists() else None,
        )
        if branded_exe.exists():
            launch_py = str(branded_exe)
            env.update(extra_env)
    except Exception:
        pass

    cmd = [
        launch_py,
        "-m",
        "speech_mcp.cli",
        "serve",
        "--host",
        eff_host,
        "--port",
        str(eff_port),
        "--watch-dir",
        eff_watch,
    ]
    if require_auth:
        cmd.append("--require-auth")

    log_path = cfg.config_dir / "daemon.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_file = log_path.open("a", encoding="utf-8")

    popen_kwargs: dict[str, Any] = {
        "stdin": subprocess.DEVNULL,
        "stdout": log_file,
        "stderr": log_file,
        "env": env,
    }
    if sys.platform == "win32":
        popen_kwargs["creationflags"] = (
            getattr(subprocess, "DETACHED_PROCESS", 0x00000008)
            | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)
            | getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
        )
    else:
        popen_kwargs["start_new_session"] = True

    proc = subprocess.Popen(cmd, **popen_kwargs)
    log_file.close()

    # Wait up to 8 seconds for /health
    deadline = time.monotonic() + 8.0
    while time.monotonic() < deadline:
        health = daemon_health(cfg, timeout=0.5)
        if health is not None:
            return {"status": "started", "pid": proc.pid, "log_path": str(log_path), "daemon": health}
        if proc.poll() is not None:
            break
        time.sleep(0.25)

    return {
        "status": "failed_to_start",
        "pid": proc.pid,
        "returncode": proc.poll(),
        "log_path": str(log_path),
    }


def stop_daemon(config: ConfigStore | None = None) -> dict[str, Any]:
    """Gracefully stop the running local speech trigger daemon."""
    cfg = config or ConfigStore()
    res = try_dispatch_to_daemon("/shutdown", {}, config=cfg, timeout=3.0)
    if res is not None:
        return {"status": "stopped", "method": "http", "response": res}

    info = _read_daemon_info(cfg)
    pid = (info or {}).get("pid")
    if pid:
        try:
            os.kill(int(pid), signal.SIGTERM)
            cfg.daemon_info_path.unlink(missing_ok=True)
            return {"status": "stopped", "method": "signal", "pid": pid}
        except Exception as exc:
            cfg.daemon_info_path.unlink(missing_ok=True)
            return {"status": "not_running", "stale_pid": pid, "detail": str(exc)}
    return {"status": "not_running"}


class _InboxWatcher:
    """Watches a local inbox folder for .txt or .json trigger files."""

    def __init__(self, watch_dir: Path, service: SpeechService) -> None:
        self.watch_dir = watch_dir
        self.processed_dir = watch_dir / "processed"
        self.service = service
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.processed_count = 0

    def start(self) -> None:
        self.watch_dir.mkdir(parents=True, exist_ok=True)
        self.processed_dir.mkdir(parents=True, exist_ok=True)
        self._thread = threading.Thread(target=self._loop, name="roshi-speech-inbox", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _archive(self, path: Path) -> None:
        dst = self.processed_dir / f"{int(time.time())}-{path.name}"
        try:
            shutil.move(str(path), str(dst))
        except Exception:
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass
        # Keep only the 50 most recent archived trigger files
        try:
            archived = sorted(self.processed_dir.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True)
            for old in archived[50:]:
                old.unlink(missing_ok=True)
        except Exception:
            pass

    def _process_file(self, path: Path) -> None:
        try:
            raw = path.read_text(encoding="utf-8", errors="replace").strip()
        except Exception:
            return
        if not raw:
            self._archive(path)
            return
        try:
            if path.suffix.lower() == ".json":
                payload = json.loads(raw)
                action = str(payload.get("action") or "speak").lower()
                if action == "notify":
                    self.service.notify(
                        event_type=payload.get("event_type") or payload.get("event") or "attention",
                        message=payload.get("message") or payload.get("text") or "",
                        title=payload.get("title") or "",
                        profile=payload.get("profile"),
                        voice_profile=payload.get("voice_profile"),
                        voice=payload.get("voice"),
                        chime=payload.get("chime"),
                        priority=payload.get("priority"),
                        interrupt=bool(payload.get("interrupt", False)),
                        chime_only=bool(payload.get("chime_only", False)),
                    )
                elif action == "chime":
                    self.service.play_audio_or_chime(chime=payload.get("chime") or "attention")
                elif action == "play":
                    self.service.play_audio_or_chime(
                        audio_path=payload.get("audio_path"),
                        chime=payload.get("chime"),
                        interrupt=bool(payload.get("interrupt", False)),
                    )
                elif action == "stop":
                    self.service.player.stop(clear_queue=True)
                else:
                    self.service.speak(
                        text=payload.get("text") or payload.get("message") or "",
                        profile=payload.get("profile"),
                        voice_profile=payload.get("voice_profile"),
                        voice=payload.get("voice"),
                        speed=payload.get("speed"),
                        language=payload.get("language"),
                        instruct=payload.get("instruct"),
                        chime=payload.get("chime"),
                        priority=payload.get("priority") or "normal",
                        interrupt=bool(payload.get("interrupt", False)),
                    )
            else:
                self.service.speak(text=raw)
            self.processed_count += 1
        except Exception as exc:
            sys.stderr.write(f"[roshi-speech-daemon] Inbox error for {path.name}: {exc}\n")
            sys.stderr.flush()
        finally:
            self._archive(path)

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                for p in sorted(self.watch_dir.iterdir()):
                    if p.is_file() and p.suffix.lower() in (".txt", ".json") and not p.name.startswith("."):
                        self._process_file(p)
            except Exception:
                pass
            self._stop.wait(0.5)


class SpeechTriggerDaemon:
    """Local HTTPS/HTTP (https://roshi.speech.local) + OpenAI-compatible TTS + drop-folder daemon sharing one warm SpeechService."""

    def __init__(
        self,
        *,
        host: str = "127.0.0.1",
        port: int = 8765,
        watch_dir: Path | None = None,
        require_auth: bool = False,
        service: SpeechService | None = None,
    ) -> None:
        self.host = host
        self.port = int(port)
        self.service = service or SpeechService()
        self.config = self.service.config
        self.settings = self.config.load_settings()
        self.require_auth = require_auth or (host not in ("127.0.0.1", "localhost", "::1"))
        self.watch_dir = watch_dir or get_inbox_dir()
        self.inbox = _InboxWatcher(self.watch_dir, self.service)
        self.started_at = time.time()
        self._httpd: ThreadingHTTPServer | None = None
        self._pull_jobs: dict[str, dict[str, Any]] = {}
        self._pull_lock = threading.Lock()

    def _start_pull_job(self, engine: str, model_id: str, *, sync: bool = False) -> dict[str, Any]:
        job_id = f"pull-{uuid.uuid4().hex[:10]}"
        rec: dict[str, Any] = {
            "job_id": job_id,
            "engine": engine,
            "model_id": model_id,
            "status": "running",
            "started_at": time.time(),
            "finished_at": None,
            "result": None,
            "error": None,
        }
        with self._pull_lock:
            self._pull_jobs[job_id] = rec

        def _run() -> None:
            try:
                eng = (engine or "").strip().lower()
                if eng == "kokoro":
                    var = (model_id or "fp32").strip().lower()
                    if var not in ("fp32", "fp16", "int8"):
                        var = "fp32"
                    res = ensure_dependencies(profile="fast", kokoro_variant=var)
                elif eng == "magpie":
                    res = ensure_dependencies(profile="magpie")
                elif eng == "qwen3":
                    res = pull_qwen_model(model_id or "1.7b-custom")
                else:
                    raise ValueError(f"Unsupported engine for model pull: {engine}")
                ok = res.get("status") in ("ok", "partial") if isinstance(res, dict) else True
                with self._pull_lock:
                    rec["status"] = "ok" if ok else "error"
                    rec["result"] = res
                    rec["error"] = None if ok else (res.get("stderr_tail") or "Model pull returned error.")
                    rec["finished_at"] = time.time()
            except Exception as exc:
                with self._pull_lock:
                    rec["status"] = "error"
                    rec["error"] = str(exc)
                    rec["finished_at"] = time.time()

        if sync:
            _run()
            return dict(rec)
        threading.Thread(target=_run, name=f"roshi-speech-{job_id}", daemon=True).start()
        return dict(rec)

    def _build_handler(self) -> type[BaseHTTPRequestHandler]:
        daemon = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                sys.stderr.write(f"[roshi-speech-daemon] {self.address_string()} - {format % args}\n")
                sys.stderr.flush()

            def send_response(self, code: int, message: str | None = None) -> None:
                self._rsh_nosniff_sent = False
                super().send_response(code, message)

            def send_header(self, keyword: str, value: str) -> None:
                if str(keyword or "").strip().lower() == "x-content-type-options":
                    self._rsh_nosniff_sent = True
                super().send_header(keyword, value)

            def end_headers(self) -> None:
                if not getattr(self, "_rsh_capturing_html", False):
                    if not getattr(self, "_rsh_nosniff_sent", False):
                        self._rsh_nosniff_sent = True
                        self.send_header("X-Content-Type-Options", "nosniff")
                    if (
                        not getattr(self, "_rsh_cors_injected", False)
                        and getattr(self, "_rsh_cors_origin", None)
                    ):
                        self._rsh_cors_injected = True
                        self.send_header("Access-Control-Allow-Origin", str(self._rsh_cors_origin))
                        self.send_header("Vary", "Origin")
                        self.send_header("Access-Control-Allow-Credentials", "true")
                super().end_headers()

            def _enforce_http_security(self, method: str, path: str) -> bool:
                from .lan_share import enforce_handler_http_security

                h_cfg = load_hosting_config(daemon.config.config_dir)
                return enforce_handler_http_security(
                    self,
                    method,
                    path,
                    local_hostname="roshi.speech.local",
                    intranet_enabled=(
                        str(h_cfg.get("mode") or "local_only") == "intranet"
                        or daemon.host in ("0.0.0.0", "::")
                    ),
                    allow_non_json_paths=("/api/v1/reference/upload",),
                )

            def do_OPTIONS(self) -> None:  # noqa: N802
                path = urllib.parse.urlparse(self.path).path
                self._enforce_http_security("OPTIONS", path)

            def _send_json(
                self,
                code: int,
                data: dict[str, Any],
                extra_headers: dict[str, str] | None = None,
            ) -> None:
                raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                self.send_header("Cache-Control", "no-store")
                if extra_headers:
                    for k, v in extra_headers.items():
                        self.send_header(k, v)
                self.end_headers()
                self.wfile.write(raw)

            def _send_bytes(self, code: int, data: bytes, content_type: str) -> None:
                self.send_response(code)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def _send_audio_file(self, file_path: Path, *, download: bool = False) -> None:
                size = file_path.stat().st_size
                ext = file_path.suffix.lower().lstrip(".")
                mime = {
                    "wav": "audio/wav",
                    "mp3": "audio/mpeg",
                    "ogg": "audio/ogg",
                    "flac": "audio/flac",
                    "opus": "audio/opus",
                    "m4a": "audio/mp4",
                    "webm": "audio/webm",
                }.get(ext) or (mimetypes.guess_type(str(file_path))[0] or "application/octet-stream")

                range_hdr = self.headers.get("Range")
                start = 0
                end = size - 1
                status = 200
                if range_hdr and range_hdr.startswith("bytes="):
                    spec = range_hdr[6:].split(",", 1)[0].strip()
                    if "-" in spec:
                        s_part, e_part = spec.split("-", 1)
                        try:
                            if s_part:
                                start = max(0, int(s_part))
                                end = int(e_part) if e_part else size - 1
                            elif e_part:
                                tail = int(e_part)
                                start = max(0, size - tail)
                                end = size - 1
                            end = min(end, size - 1)
                            if start > end or start >= size:
                                self.send_response(416)
                                self.send_header("Content-Range", f"bytes */{size}")
                                self.end_headers()
                                return
                            status = 206
                        except ValueError:
                            start, end, status = 0, size - 1, 200

                length = max(0, end - start + 1)
                self.send_response(status)
                self.send_header("Content-Type", mime)
                self.send_header("Accept-Ranges", "bytes")
                self.send_header("Content-Length", str(length))
                if status == 206:
                    self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
                if download:
                    self.send_header("Content-Disposition", f'attachment; filename="{file_path.name}"')
                self.end_headers()
                with file_path.open("rb") as fh:
                    fh.seek(start)
                    remaining = length
                    while remaining > 0:
                        chunk = fh.read(min(65536, remaining))
                        if not chunk:
                            break
                        self.wfile.write(chunk)
                        remaining -= len(chunk)

            def _check_auth(self) -> bool:
                is_local = is_loopback_request(self.client_address[0], self.headers)
                h_cfg = load_hosting_config(daemon.config.config_dir)
                if not is_local:
                    if h_cfg["mode"] != "intranet":
                        self._send_json(
                            403,
                            {"status": "forbidden", "error": "Service is in local_only mode; LAN access is disabled."},
                        )
                        return False
                    if h_cfg.get("require_auth", True):
                        expected = get_effective_bearer_token(
                            daemon.config.config_dir,
                            explicit_token="",
                        ) or daemon.config.load_settings().daemon_token
                        if not verify_bearer_token(self.headers.get("Authorization", ""), expected):
                            self._send_json(
                                401,
                                {"status": "unauthorized", "error": "Missing or invalid Bearer token."},
                                extra_headers={"WWW-Authenticate": "Bearer"},
                            )
                            return False
                    return True
                if not daemon.require_auth:
                    return True
                token = daemon.config.load_settings().daemon_token
                if not token:
                    return True
                if verify_bearer_token(self.headers.get("Authorization", ""), token):
                    return True
                self._send_json(
                    401,
                    {"status": "unauthorized", "error": "Missing or invalid Bearer token."},
                    extra_headers={"WWW-Authenticate": "Bearer"},
                )
                return False

            def _read_json(self, max_bytes: int = 2_000_000) -> dict[str, Any]:
                length = int(self.headers.get("Content-Length", "0") or "0")
                if length <= 0:
                    return {}
                if length > max_bytes:
                    raise ValueError(f"Request body too large ({length} bytes > {max_bytes}).")
                raw = self.rfile.read(length).decode("utf-8", errors="replace")
                return json.loads(raw) if raw.strip() else {}

            def do_DELETE(self) -> None:  # noqa: N802
                parsed = urllib.parse.urlparse(self.path)
                path = parsed.path
                if not self._enforce_http_security("DELETE", path):
                    return
                if not self._check_auth():
                    return
                try:
                    if path.startswith("/api/v1/generated/"):
                        fname = urllib.parse.unquote(path[len("/api/v1/generated/") :])
                        daemon.service.delete_generated_audio(fname)
                        self._send_json(200, {"status": "deleted", "filename": fname})
                        return
                    if path.startswith("/api/v1/reference/"):
                        fname = urllib.parse.unquote(path[len("/api/v1/reference/") :])
                        daemon.service.delete_reference_clip(fname)
                        self._send_json(200, {"status": "deleted", "filename": fname})
                        return
                    self._send_json(404, {"error": f"Unknown DELETE endpoint: {self.path}"})
                except FileNotFoundError as exc:
                    self._send_json(404, {"status": "error", "error": str(exc)})
                except ValueError as exc:
                    self._send_json(400, {"status": "error", "error": str(exc)})
                except Exception as exc:
                    self._send_json(500, {"status": "error", "error": str(exc)})

            def do_GET(self) -> None:  # noqa: N802
                parsed = urllib.parse.urlparse(self.path)
                path = parsed.path
                qs = urllib.parse.parse_qs(parsed.query)
                if not self._enforce_http_security("GET", path):
                    return

                if path in ("/health", "/api/v1/health"):
                    h_cfg = load_hosting_config(daemon.config.config_dir)
                    self._send_json(
                        200,
                        {
                            "status": "ok",
                            "service": "roshi-speech-mcp",
                            "url": SPEECH_DAEMON_URL,
                            "local_hostname": "roshi.speech.local",
                            "hosting_mode": h_cfg["mode"],
                            "pid": os.getpid(),
                            "host": daemon.host,
                            "port": daemon.port,
                            "uptime_seconds": round(time.time() - daemon.started_at, 1),
                            "watch_dir": str(daemon.watch_dir),
                            "inbox_processed": daemon.inbox.processed_count,
                            "kokoro_warm": daemon.service.kokoro_engine._kokoro is not None,
                            "qwen_warm": daemon.service.qwen_engine._proc is not None
                            and daemon.service.qwen_engine._proc.poll() is None,
                            "playback": daemon.service.player.status(),
                        },
                    )
                    return

                if path in ("/", "/index.html"):
                    if not is_loopback_request(self.client_address[0], self.headers):
                        h_cfg = load_hosting_config(daemon.config.config_dir)
                        if h_cfg["mode"] != "intranet":
                            self._send_json(
                                403,
                                {"status": "forbidden", "error": "Service is in local_only mode; LAN access is disabled."},
                            )
                            return
                    self._send_bytes(200, SPEECH_DASHBOARD_HTML.encode("utf-8"), "text/html; charset=utf-8")
                    return

                if path == "/manifest.webmanifest":
                    if not is_loopback_request(self.client_address[0], self.headers):
                        h_cfg = load_hosting_config(daemon.config.config_dir)
                        if h_cfg["mode"] != "intranet":
                            self._send_json(
                                403,
                                {"status": "forbidden", "error": "Service is in local_only mode; LAN access is disabled."},
                            )
                            return
                    manifest_bytes = json.dumps(build_manifest_json(), indent=2).encode("utf-8")
                    self._send_bytes(200, manifest_bytes, "application/manifest+json; charset=utf-8")
                    return

                if path == "/sw.js":
                    if not is_loopback_request(self.client_address[0], self.headers):
                        h_cfg = load_hosting_config(daemon.config.config_dir)
                        if h_cfg["mode"] != "intranet":
                            self._send_json(
                                403,
                                {"status": "forbidden", "error": "Service is in local_only mode; LAN access is disabled."},
                            )
                            return
                    sw_bytes = SERVICE_WORKER_JS.encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "application/javascript; charset=utf-8")
                    self.send_header("Cache-Control", "no-cache")
                    self.send_header("Service-Worker-Allowed", "/")
                    self.send_header("Content-Length", str(len(sw_bytes)))
                    self.end_headers()
                    self.wfile.write(sw_bytes)
                    return

                if path.startswith("/assets/"):
                    rel = path[len("/assets/") :].lstrip("/")
                    if ".." in rel or "/" in rel or "\\" in rel:
                        self._send_json(400, {"error": "Invalid asset path"})
                        return
                    asset = _ASSETS_DIR / rel
                    if asset.exists() and asset.is_file():
                        ctype = mimetypes.guess_type(str(asset))[0] or "application/octet-stream"
                        self._send_bytes(200, asset.read_bytes(), ctype)
                        return
                    self._send_json(404, {"error": "Asset not found"})
                    return

                if not self._check_auth():
                    return

                if path == "/api/v1/app/status":
                    self._send_json(200, get_app_status(state_dir=daemon.config.config_dir))
                    return

                if path == "/api/v1/hosting":
                    want_reveal = (qs.get("reveal_token") or ["0"])[0].strip().lower() in ("1", "true", "yes")
                    if want_reveal:
                        try:
                            info = reveal_bearer_token(
                                daemon.config.config_dir,
                                client_ip=self.client_address[0],
                                headers=self.headers,
                                port=daemon.port,
                            )
                            self._send_json(200, info)
                        except PermissionError as exc:
                            self._send_json(403, {"error": str(exc)})
                        return
                    self._send_json(200, get_hosting_info(daemon.config.config_dir, port=daemon.port))
                    return

                if path == "/api/v1/status":
                    s = daemon.config.load_settings()
                    safe_settings = {k: v for k, v in s.to_dict().items() if k != "daemon_token"}
                    qst = daemon.service.qwen_engine.status()
                    kst = daemon.service.kokoro_engine.status()
                    self._send_json(
                        200,
                        {
                            "status": "ok",
                            "service": "roshi-speech-mcp",
                            "url": f"{SPEECH_DAEMON_URL}/",
                            "local_hostname": "roshi.speech.local",
                            "uptime_seconds": round(time.time() - daemon.started_at, 1),
                            "watch_dir": str(daemon.watch_dir),
                            "inbox_processed": daemon.inbox.processed_count,
                            "kokoro_warm": kst["warm"],
                            "kokoro_variant": kst.get("variant"),
                            "qwen_warm": qst["warm"],
                            "qwen_loaded_model": qst.get("loaded_model_id"),
                            "qwen_loaded_alias": qst.get("loaded_alias"),
                            "playback": daemon.service.player.status(),
                            "in_quiet_hours_now": daemon.config.is_quiet_hours(s),
                            "profile_count": len(daemon.config.list_profiles()),
                            "settings": safe_settings,
                        },
                    )
                    return

                if path in ("/api/v1/studio/state", "/api/v1/studio/models"):
                    self._send_json(200, daemon.service.get_studio_models_state())
                    return

                if path == "/api/v1/chime/preview":
                    cname = (qs.get("name") or ["ping"])[0]
                    wav_arr = synthesize_chime(cname, sample_rate=24000)
                    import numpy as _np

                    pcm = (_np.clip(wav_arr, -1.0, 1.0) * 32767.0).astype("<i2")
                    buf = io.BytesIO()
                    with wave.open(buf, "wb") as wf:
                        wf.setnchannels(1)
                        wf.setsampwidth(2)
                        wf.setframerate(24000)
                        wf.writeframes(pcm.tobytes())
                    self._send_bytes(200, buf.getvalue(), "audio/wav")
                    return

                if path == "/api/v1/generated":
                    limit = int((qs.get("limit") or ["80"])[0] or "80")
                    self._send_json(
                        200,
                        {
                            "status": "ok",
                            "output_dir": str(daemon.service._generated_dir()),
                            "items": daemon.service.list_generated_audio(limit=limit),
                        },
                    )
                    return

                if path.startswith("/api/v1/generated/"):
                    fname = urllib.parse.unquote(path[len("/api/v1/generated/") :])
                    want_dl = (qs.get("download") or ["0"])[0].strip().lower() in ("1", "true", "yes")
                    try:
                        fpath = daemon.service.resolve_generated_audio_path(fname)
                        self._send_audio_file(fpath, download=want_dl)
                    except FileNotFoundError as exc:
                        self._send_json(404, {"status": "error", "error": str(exc)})
                    except ValueError as exc:
                        self._send_json(400, {"status": "error", "error": str(exc)})
                    return

                if path == "/api/v1/reference":
                    self._send_json(
                        200,
                        {
                            "status": "ok",
                            "reference_dir": str(daemon.service._reference_dir()),
                            "items": daemon.service.list_reference_clips(),
                        },
                    )
                    return

                if path.startswith("/api/v1/reference/"):
                    fname = urllib.parse.unquote(path[len("/api/v1/reference/") :])
                    try:
                        ref_dir = daemon.service._reference_dir().resolve()
                        clean = daemon.service._safe_filename(fname)
                        fpath = (ref_dir / clean).resolve()
                        if fpath.parent != ref_dir or not fpath.is_file():
                            raise FileNotFoundError(f"Reference clip not found: {clean}")
                        self._send_audio_file(fpath, download=False)
                    except FileNotFoundError as exc:
                        self._send_json(404, {"status": "error", "error": str(exc)})
                    except ValueError as exc:
                        self._send_json(400, {"status": "error", "error": str(exc)})
                    return

                if path == "/api/v1/profiles":
                    self._send_json(200, {"status": "ok", "profiles": daemon.config.list_profiles()})
                    return

                if path == "/api/v1/models/pull/status":
                    jid = (qs.get("job_id") or [""])[0]
                    with daemon._pull_lock:
                        if jid:
                            job = daemon._pull_jobs.get(jid)
                            if not job:
                                self._send_json(404, {"status": "error", "error": f"Unknown pull job_id: {jid}"})
                                return
                            self._send_json(200, dict(job))
                        else:
                            self._send_json(200, {"status": "ok", "jobs": list(daemon._pull_jobs.values())})
                    return

                if path == "/queue":
                    self._send_json(200, daemon.service.player.status())
                elif path == "/voices":
                    self._send_json(200, daemon.service.list_voices("all"))
                else:
                    self._send_json(404, {"error": f"Unknown endpoint: {self.path}"})

            def do_POST(self) -> None:  # noqa: N802
                parsed = urllib.parse.urlparse(self.path)
                path = parsed.path
                if not self._enforce_http_security("POST", path):
                    return
                if not self._check_auth():
                    return
                is_local = is_loopback_request(self.client_address[0], self.headers)

                if path == "/api/v1/reference/upload":
                    ctype = (self.headers.get("Content-Type") or "").lower()
                    if "application/json" not in ctype:
                        try:
                            length = int(self.headers.get("Content-Length", "0") or "0")
                            if length <= 0 or length > 26_000_000:
                                raise ValueError("Invalid upload size (1 B – 25 MB).")
                            raw_bytes = self.rfile.read(length)
                            fname = urllib.parse.unquote(self.headers.get("X-Filename") or "reference.wav")
                            res = daemon.service.save_reference_clip(fname, raw_bytes)
                            self._send_json(200, res)
                        except ValueError as exc:
                            self._send_json(400, {"status": "error", "error": str(exc)})
                        except Exception as exc:
                            self._send_json(500, {"status": "error", "error": str(exc)})
                        return

                try:
                    max_sz = 36_000_000 if path == "/api/v1/reference/upload" else 2_000_000
                    body = self._read_json(max_bytes=max_sz)
                except Exception as exc:
                    self._send_json(400, {"error": f"Invalid JSON body: {exc}"})
                    return

                try:
                    if path == "/api/v1/reference/upload":
                        fname = str(body.get("filename") or "reference.wav")
                        b64 = str(body.get("data_base64") or "").strip()
                        if "," in b64 and b64.lower().startswith("data:"):
                            b64 = b64.split(",", 1)[1]
                        if not b64:
                            raise ValueError("Missing data_base64 payload.")
                        raw_bytes = base64.b64decode(b64, validate=True)
                        res = daemon.service.save_reference_clip(fname, raw_bytes)
                        self._send_json(200, res)
                        return

                    if path == "/api/v1/reference/transcribe":
                        ref_audio = str(body.get("ref_audio") or body.get("filename") or "").strip()
                        res = daemon.service.transcribe_reference_clip(ref_audio, allow_arbitrary=is_local)
                        code = 422 if res.get("status") == "transcription_mcp_not_installed" else 200
                        self._send_json(code, res)
                        return

                    if path == "/api/v1/audition":
                        raw_ref = str(body.get("ref_audio") or "").strip()
                        safe_ref = (
                            daemon.service.resolve_reference_clip_path(raw_ref, allow_arbitrary=is_local)
                            if raw_ref
                            else None
                        )
                        res = daemon.service.synthesize(
                            text=body.get("text") or "Hello from Roshi's Speech Studio.",
                            profile=body.get("profile"),
                            voice_profile=body.get("voice_profile"),
                            voice=body.get("voice"),
                            speed=body.get("speed"),
                            language=body.get("language"),
                            instruct=body.get("instruct"),
                            voice_description=body.get("voice_description"),
                            ref_audio=safe_ref,
                            ref_text=body.get("ref_text"),
                            quality_model=body.get("quality_model"),
                            kokoro_variant=body.get("kokoro_variant"),
                            clean_markdown=body.get("clean_markdown"),
                            max_chars=400,
                            allow_fallback=body.get("allow_fallback"),
                        )
                        audio = prepend_chime(res.samples, res.sample_rate, body.get("chime"))
                        import numpy as _np

                        pcm = (_np.clip(audio, -1.0, 1.0) * 32767.0).astype("<i2")
                        buf = io.BytesIO()
                        with wave.open(buf, "wb") as wf:
                            wf.setnchannels(1 if pcm.ndim == 1 else pcm.shape[1])
                            wf.setsampwidth(2)
                            wf.setframerate(int(res.sample_rate))
                            wf.writeframes(pcm.tobytes())
                        wav_bytes = buf.getvalue()
                        self.send_response(200)
                        self.send_header("Content-Type", "audio/wav")
                        self.send_header("Content-Length", str(len(wav_bytes)))
                        self.send_header("Cache-Control", "no-store")
                        self.send_header("X-Speech-Engine", str(res.engine))
                        self.send_header("X-Speech-Model", str(res.model))
                        self.send_header("X-Speech-Voice", str(res.voice))
                        self.send_header("X-Speech-Duration", str(res.duration_seconds))
                        self.send_header("X-Speech-Latency", str(res.synthesis_seconds))
                        if res.fallback_note:
                            self.send_header("X-Speech-Fallback", res.fallback_note[:240])
                        self.end_headers()
                        self.wfile.write(wav_bytes)
                        return

                    if path == "/api/v1/profiles":
                        act = str(body.get("action") or "save").strip().lower()
                        name = str(body.get("name") or "").strip()
                        if not name:
                            raise ValueError("Profile name is required.")
                        if act == "delete":
                            ok = daemon.config.delete_profile(name)
                            if not ok:
                                self._send_json(404, {"status": "not_found", "error": f"Custom profile '{name}' not found."})
                                return
                            self._send_json(200, {"status": "deleted", "name": name, "profiles": daemon.config.list_profiles()})
                            return
                        raw_ref = str(body.get("ref_audio") or "").strip()
                        safe_ref = (
                            daemon.service.resolve_reference_clip_path(raw_ref, allow_arbitrary=is_local)
                            if raw_ref
                            else ""
                        )
                        vp = VoiceProfile(
                            name=name,
                            engine=str(body.get("engine") or "kokoro"),
                            profile=str(body.get("profile") or "fast"),
                            voice=str(body.get("voice") or "af_heart"),
                            speed=float(body.get("speed") if body.get("speed") is not None else 1.0),
                            language=str(body.get("language") or "en-us"),
                            instruct=str(body.get("instruct") or ""),
                            voice_description=str(body.get("voice_description") or ""),
                            ref_audio=safe_ref,
                            ref_text=str(body.get("ref_text") or ""),
                            chime=str(body.get("chime") or ""),
                            notes=str(body.get("notes") or ""),
                        )
                        daemon.config.save_profile(vp)
                        self._send_json(200, {"status": "saved", "profile": vp.to_dict(), "profiles": daemon.config.list_profiles()})
                        return

                    if path == "/api/v1/models/pull":
                        engine_arg = str(body.get("engine") or "kokoro").strip().lower()
                        model_arg = str(body.get("model_id") or body.get("variant") or "").strip()
                        job = daemon._start_pull_job(engine_arg, model_arg, sync=bool(body.get("sync", False)))
                        self._send_json(200, job)
                        return

                    if path == "/api/v1/models/load":
                        engine_arg = str(body.get("engine") or "qwen3").strip().lower()
                        model_arg = str(body.get("model_id") or body.get("variant") or "").strip()
                        if engine_arg == "kokoro":
                            res = daemon.service.kokoro_engine.warm_load(variant=model_arg or "auto")
                            res["status"] = "ok"
                        elif engine_arg == "qwen3":
                            res = daemon.service.qwen_engine.warm_load(
                                model_alias=model_arg or "1.7b-custom",
                                reclaim_vram=bool(body.get("reclaim_vram", False)),
                            )
                        else:
                            raise ValueError(f"Engine '{engine_arg}' does not require warm loading.")
                        self._send_json(200, res)
                        return

                    if path == "/api/v1/models/unload":
                        engine_arg = str(body.get("engine") or "qwen3").strip().lower()
                        out: dict[str, Any] = {"status": "ok"}
                        if engine_arg in ("qwen3", "all"):
                            out["qwen3"] = daemon.service.qwen_engine.unload()
                        if engine_arg in ("kokoro", "all"):
                            out["kokoro"] = daemon.service.kokoro_engine.unload()
                        self._send_json(200, out)
                        return

                    if path == "/api/v1/vram/reclaim":
                        dry_run = bool(body.get("dry_run", True))
                        res = request_model_manager_reclaim(
                            unload_managed=bool(body.get("unload_managed", True)),
                            unload_ollama=bool(body.get("unload_ollama", True)),
                            dry_run=dry_run,
                        )
                        if res is None:
                            local_unloaded = daemon.service.qwen_engine.unload() if not dry_run else {"dry_run": True}
                            self._send_json(
                                200,
                                {
                                    "status": "model_manager_offline",
                                    "local_qwen": local_unloaded,
                                },
                            )
                            return
                        self._send_json(200, res)
                        return

                    if path == "/api/v1/settings":
                        allowed_keys = {
                            "default_profile",
                            "default_voice",
                            "default_magpie_voice",
                            "default_magpie_language",
                            "default_quality_voice",
                            "default_quality_model",
                            "default_speed",
                            "default_language",
                            "default_device",
                            "volume",
                            "muted",
                            "quiet_hours",
                            "quiet_hours_allow_urgent",
                            "cooldown_seconds",
                            "max_spoken_chars",
                            "clean_markdown",
                            "allow_fallback",
                        }
                        updates = {k: v for k, v in body.items() if k in allowed_keys}
                        s = daemon.config.update_settings(**updates)
                        safe_settings = {k: v for k, v in s.to_dict().items() if k != "daemon_token"}
                        self._send_json(200, {"status": "updated", "settings": safe_settings})
                        return

                    if path == "/api/v1/app/install":
                        if not is_loopback_request(self.client_address[0], self.headers):
                            self._send_json(
                                403,
                                {"status": "forbidden", "error": "Desktop app installation is strictly restricted to loopback requests."},
                            )
                            return
                        create_desktop = bool(body.get("create_desktop_shortcut", True))
                        res = install_local_desktop_app(
                            port=daemon.port,
                            state_dir=daemon.config.config_dir,
                            create_desktop_shortcut=create_desktop,
                        )
                        self._send_json(200, res)
                    elif path == "/api/v1/app/dismiss-install":
                        if not is_loopback_request(self.client_address[0], self.headers):
                            self._send_json(
                                403,
                                {"status": "forbidden", "error": "Dismissing the local app install prompt is strictly restricted to loopback requests."},
                            )
                            return
                        res = dismiss_app_install_prompt(state_dir=daemon.config.config_dir)
                        self._send_json(200, res)
                    elif path == "/api/v1/app/open":
                        if not is_loopback_request(self.client_address[0], self.headers):
                            self._send_json(
                                403,
                                {"status": "forbidden", "error": "Opening a local desktop window is strictly restricted to loopback requests."},
                            )
                            return
                        prefer_installed = bool(body.get("prefer_installed_app", True))
                        res = open_dashboard_window(
                            port=daemon.port,
                            state_dir=daemon.config.config_dir,
                            ensure_running_fn=lambda: True,
                            allow_daemon_delegation=False,
                            prefer_installed_app=prefer_installed,
                        )
                        self._send_json(200, res)
                    elif path == "/api/v1/hosting":
                        action = str(body.get("action") or "").strip().lower().replace("-", "_")
                        want_reveal = action == "reveal_token" or bool(body.get("reveal_token", False))
                        if want_reveal:
                            try:
                                info = reveal_bearer_token(
                                    daemon.config.config_dir,
                                    client_ip=self.client_address[0],
                                    headers=self.headers,
                                    port=daemon.port,
                                )
                                self._send_json(200, info)
                            except PermissionError as exc:
                                self._send_json(403, {"error": str(exc)})
                            return
                        if action:
                            res = handle_hosting_action(
                                action=action,
                                require_auth=bool(body.get("require_auth", True)),
                                state_dir=daemon.config.config_dir,
                                port=daemon.port,
                            )
                        elif "mode" in body:
                            res = set_hosting_mode(
                                mode=str(body.get("mode") or "local_only"),
                                require_auth=bool(body.get("require_auth", True)),
                                rotate_token=bool(body.get("rotate_token", False)),
                                state_dir=daemon.config.config_dir,
                                port=daemon.port,
                            )
                        elif body.get("rotate_token"):
                            res = handle_hosting_action(
                                action="rotate_token",
                                require_auth=bool(body.get("require_auth", True)),
                                state_dir=daemon.config.config_dir,
                                port=daemon.port,
                            )
                        else:
                            res = get_hosting_info(daemon.config.config_dir, port=daemon.port)
                        self._send_json(200, res)
                    elif path == "/speak":
                        raw_ref = str(body.get("ref_audio") or "").strip()
                        safe_ref = (
                            daemon.service.resolve_reference_clip_path(raw_ref, allow_arbitrary=is_local)
                            if raw_ref
                            else None
                        )
                        res = daemon.service.speak(
                            text=body.get("text") or body.get("message") or "",
                            profile=body.get("profile"),
                            voice_profile=body.get("voice_profile"),
                            voice=body.get("voice"),
                            speed=body.get("speed"),
                            language=body.get("language"),
                            instruct=body.get("instruct"),
                            voice_description=body.get("voice_description"),
                            ref_audio=safe_ref,
                            ref_text=body.get("ref_text"),
                            quality_model=body.get("quality_model"),
                            kokoro_variant=body.get("kokoro_variant"),
                            chime=body.get("chime"),
                            priority=body.get("priority") or "normal",
                            interrupt=bool(body.get("interrupt", False)),
                            wait=bool(body.get("wait", False)),
                            device=body.get("device"),
                            volume=body.get("volume"),
                            save_path=body.get("save_path") if is_local else None,
                            audio_format=body.get("audio_format"),
                            clean_markdown=body.get("clean_markdown"),
                            allow_fallback=body.get("allow_fallback"),
                            dedupe_key=body.get("dedupe_key") or "",
                        )
                        self._send_json(200, res)
                    elif path == "/notify":
                        res = daemon.service.notify(
                            event_type=body.get("event_type") or body.get("event") or "attention",
                            message=body.get("message") or body.get("text") or "",
                            title=body.get("title") or "",
                            profile=body.get("profile"),
                            voice_profile=body.get("voice_profile"),
                            voice=body.get("voice"),
                            chime=body.get("chime"),
                            priority=body.get("priority"),
                            interrupt=bool(body.get("interrupt", False)),
                            wait=bool(body.get("wait", False)),
                            device=body.get("device"),
                            volume=body.get("volume"),
                            chime_only=bool(body.get("chime_only", False)),
                        )
                        self._send_json(200, res)
                    elif path == "/chime":
                        res = daemon.service.play_audio_or_chime(
                            chime=body.get("chime") or "attention",
                            device=body.get("device"),
                            volume=body.get("volume"),
                            priority=body.get("priority") or "high",
                            interrupt=bool(body.get("interrupt", False)),
                            wait=bool(body.get("wait", False)),
                        )
                        self._send_json(200, res)
                    elif path == "/play":
                        res = daemon.service.play_audio_or_chime(
                            audio_path=body.get("audio_path"),
                            chime=body.get("chime"),
                            device=body.get("device"),
                            volume=body.get("volume"),
                            priority=body.get("priority") or "normal",
                            interrupt=bool(body.get("interrupt", False)),
                            wait=bool(body.get("wait", False)),
                        )
                        self._send_json(200, res)
                    elif path == "/generate":
                        raw_ref = str(body.get("ref_audio") or "").strip()
                        safe_ref = (
                            daemon.service.resolve_reference_clip_path(raw_ref, allow_arbitrary=is_local)
                            if raw_ref
                            else None
                        )
                        res = daemon.service.generate_audio_file(
                            text=body.get("text") or "",
                            output_path=body.get("output_path") if is_local else None,
                            audio_format=body.get("format") or body.get("audio_format") or "wav",
                            profile=body.get("profile"),
                            voice_profile=body.get("voice_profile"),
                            voice=body.get("voice"),
                            speed=body.get("speed"),
                            language=body.get("language"),
                            instruct=body.get("instruct"),
                            voice_description=body.get("voice_description"),
                            ref_audio=safe_ref,
                            ref_text=body.get("ref_text"),
                            quality_model=body.get("quality_model"),
                            kokoro_variant=body.get("kokoro_variant"),
                            chime=body.get("chime"),
                            clean_markdown=bool(body.get("clean_markdown", False)),
                            play=bool(body.get("play", False)),
                            wait=bool(body.get("wait", False)),
                            allow_fallback=bool(body.get("allow_fallback", False)),
                        )
                        self._send_json(200, res)
                    elif path == "/stop":
                        res = daemon.service.player.stop(clear_queue=bool(body.get("clear_queue", True)))
                        self._send_json(200, res)
                    elif path == "/unload":
                        res = daemon.service.qwen_engine.unload()
                        self._send_json(200, res)
                    elif path == "/shutdown":
                        self._send_json(200, {"status": "shutting_down"})
                        threading.Thread(target=daemon.shutdown, daemon=True).start()
                    elif path == "/v1/audio/speech":
                        # OpenAI-compatible local TTS endpoint
                        model_in = str(body.get("model") or "fast").lower()
                        profile_map = {
                            "tts-1": "fast",
                            "kokoro": "fast",
                            "fast": "fast",
                            "magpie": "magpie",
                            "nemo": "magpie",
                            "balanced": "magpie",
                            "tts-1-hd": "quality",
                            "qwen3": "quality",
                            "quality": "quality",
                            "instant": "instant",
                            "system": "instant",
                        }
                        prof = profile_map.get(model_in, "fast")
                        voice_in = str(body.get("voice") or "")
                        # Map OpenAI voice aliases nicely to Kokoro voices when on fast profile
                        oai_voice_map = {
                            "alloy": "af_alloy",
                            "echo": "am_echo",
                            "fable": "bm_fable",
                            "onyx": "am_onyx",
                            "nova": "af_nova",
                            "shimmer": "af_heart",
                        }
                        if prof == "fast" and voice_in.lower() in oai_voice_map:
                            voice_in = oai_voice_map[voice_in.lower()]
                        fmt = str(body.get("response_format") or "wav").lower()
                        res = daemon.service.synthesize(
                            text=str(body.get("input") or ""),
                            profile=prof,
                            voice=voice_in or None,
                            speed=body.get("speed"),
                            instruct=body.get("instructions") or body.get("instruct"),
                            clean_markdown=False,
                            allow_fallback=True,
                        )
                        with tempfile.NamedTemporaryFile(suffix=f".{fmt}", delete=False) as tmp:
                            tmp_path = Path(tmp.name)
                        try:
                            saved = save_audio_file(res.samples, res.sample_rate, tmp_path, audio_format=fmt)
                            actual = Path(saved["path"])
                            audio_bytes = actual.read_bytes()
                            mime = {
                                "wav": "audio/wav",
                                "mp3": "audio/mpeg",
                                "ogg": "audio/ogg",
                                "flac": "audio/flac",
                                "opus": "audio/opus",
                                "m4a": "audio/mp4",
                            }.get(saved["format"], "application/octet-stream")
                            self.send_response(200)
                            self.send_header("Content-Type", mime)
                            self.send_header("Content-Length", str(len(audio_bytes)))
                            self.end_headers()
                            self.wfile.write(audio_bytes)
                        finally:
                            tmp_path.unlink(missing_ok=True)
                    else:
                        self._send_json(404, {"error": f"Unknown endpoint: {self.path}"})
                except MissingDependenciesError as exc:
                    self._send_json(422, exc.payload)
                except FileNotFoundError as exc:
                    self._send_json(404, {"status": "error", "error": str(exc)})
                except ValueError as exc:
                    self._send_json(400, {"status": "error", "error": str(exc)})
                except Exception as exc:
                    self._send_json(500, {"status": "error", "error": str(exc)})

        return Handler

    def serve_forever(self) -> None:
        from .hosting import LOCAL_HOSTNAME as _LAN_CANON_HOST, get_effective_bearer_token
        from .lan_share import wrap_handler_with_lan_share

        def _lan_state(_h: Any) -> dict[str, Any]:
            hc = load_hosting_config(self.config.config_dir)
            tok = str(
                get_effective_bearer_token(self.config.config_dir)
                or self.settings.daemon_token
                or hc.get("bearer_token")
                or ""
            ).strip()
            return {
                "intranet_enabled": str(hc.get("mode") or "local_only") == "intranet" or self.host in ("0.0.0.0", "::"),
                "require_auth": bool(hc.get("require_auth", True)),
                "bearer_token": tok,
                "port": int(self.port),
            }

        wrapped_handler = wrap_handler_with_lan_share(
            self._build_handler(),
            service_name="Roshi's Speech Studio",
            local_hostname=_LAN_CANON_HOST,
            get_state_fn=_lan_state,
            allow_non_json_paths=("/api/v1/reference/upload",),
        )
        from .lan_share import bind_http_server_with_fallback

        self._httpd, _actual_port, _fell_back = bind_http_server_with_fallback(
            ThreadingHTTPServer, self.host, self.port, wrapped_handler
        )
        actual_port = self._httpd.server_address[1]
        self.port = actual_port
        _atomic_write_json(
            self.config.daemon_info_path,
            {
                "pid": os.getpid(),
                "host": self.host,
                "port": actual_port,
                "token": self.settings.daemon_token,
                "require_auth": self.require_auth,
                "watch_dir": str(self.watch_dir),
                "started_at": self.started_at,
            },
        )
        self.inbox.start()
        if not os.environ.get("PYTEST_CURRENT_TEST"):
            try:
                from .roshi_ecosystem import register_async

                h_cfg = load_hosting_config(self.config.config_dir)
                register_async(
                    server_id="roshi-speech-mcp",
                    name="Roshi's Speech MCP",
                    blurb="100% local speech output, chimes, Kokoro-82M / Magpie / Qwen3-TTS, and trigger daemon.",
                    local_hostname="roshi.speech.local",
                    port=actual_port,
                    bind_host=self.host,
                    expected_exposure=h_cfg["mode"],
                    category="media",
                    avatar_preset="media-wave",
                    health_url=f"{SPEECH_DAEMON_URL}/health",
                )
            except Exception:
                pass
        sys.stderr.write(
            f"[roshi-speech-daemon] Ready at {SPEECH_DAEMON_URL} "
            f"(internal bind {self.host}:{actual_port}, inbox: {self.watch_dir})\n"
        )
        sys.stderr.flush()
        try:
            self._httpd.serve_forever()
        finally:
            self.inbox.stop()
            self.service.qwen_engine.unload()
            try:
                self.config.daemon_info_path.unlink(missing_ok=True)
            except OSError:
                pass

    def shutdown(self) -> None:
        self.inbox.stop()
        if self._httpd is not None:
            self._httpd.shutdown()
            self._httpd.server_close()
