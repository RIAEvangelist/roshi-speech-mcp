"""Local trigger daemon: HTTPS/HTTP API at https://roshi.speech.local (including OpenAI /v1/audio/speech), drop-folder inbox watcher, and shared warm playback queue."""

from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from .audio_out import save_audio_file
from .config import ConfigStore, _atomic_write_json, get_inbox_dir
from .engines import SpeechService
from .roshi_ecosystem import SPEECH_DAEMON_URL, get_local_opener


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

    cmd = [
        sys.executable,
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

    env = dict(os.environ)
    repo_root = str(Path(__file__).resolve().parent.parent)
    existing_pp = env.get("PYTHONPATH", "")
    if repo_root not in existing_pp.split(os.pathsep):
        env["PYTHONPATH"] = repo_root + (os.pathsep + existing_pp if existing_pp else "")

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

    def _build_handler(self) -> type[BaseHTTPRequestHandler]:
        daemon = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                sys.stderr.write(f"[roshi-speech-daemon] {self.address_string()} - {format % args}\n")
                sys.stderr.flush()

            def _send_json(self, code: int, data: dict[str, Any]) -> None:
                raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def _check_auth(self) -> bool:
                if not daemon.require_auth:
                    return True
                token = daemon.config.load_settings().daemon_token
                if not token:
                    return True
                hdr = self.headers.get("Authorization", "")
                if hdr == f"Bearer {token}":
                    return True
                self._send_json(401, {"status": "unauthorized", "error": "Missing or invalid Bearer token."})
                return False

            def _read_json(self) -> dict[str, Any]:
                length = int(self.headers.get("Content-Length", "0") or "0")
                if length <= 0:
                    return {}
                raw = self.rfile.read(length).decode("utf-8", errors="replace")
                return json.loads(raw) if raw.strip() else {}

            def do_GET(self) -> None:  # noqa: N802
                if self.path == "/health":
                    self._send_json(
                        200,
                        {
                            "status": "ok",
                            "url": SPEECH_DAEMON_URL,
                            "local_hostname": "roshi.speech.local",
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
                if not self._check_auth():
                    return
                if self.path == "/queue":
                    self._send_json(200, daemon.service.player.status())
                elif self.path == "/voices":
                    self._send_json(200, daemon.service.list_voices("all"))
                else:
                    self._send_json(404, {"error": f"Unknown endpoint: {self.path}"})

            def do_POST(self) -> None:  # noqa: N802
                if not self._check_auth():
                    return
                try:
                    body = self._read_json()
                except Exception as exc:
                    self._send_json(400, {"error": f"Invalid JSON body: {exc}"})
                    return

                try:
                    if self.path == "/speak":
                        res = daemon.service.speak(
                            text=body.get("text") or body.get("message") or "",
                            profile=body.get("profile"),
                            voice_profile=body.get("voice_profile"),
                            voice=body.get("voice"),
                            speed=body.get("speed"),
                            language=body.get("language"),
                            instruct=body.get("instruct"),
                            voice_description=body.get("voice_description"),
                            ref_audio=body.get("ref_audio"),
                            ref_text=body.get("ref_text"),
                            chime=body.get("chime"),
                            priority=body.get("priority") or "normal",
                            interrupt=bool(body.get("interrupt", False)),
                            wait=bool(body.get("wait", False)),
                            device=body.get("device"),
                            volume=body.get("volume"),
                            save_path=body.get("save_path"),
                            audio_format=body.get("audio_format"),
                            clean_markdown=body.get("clean_markdown"),
                            allow_fallback=body.get("allow_fallback"),
                            dedupe_key=body.get("dedupe_key") or "",
                        )
                        self._send_json(200, res)
                    elif self.path == "/notify":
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
                    elif self.path == "/chime":
                        res = daemon.service.play_audio_or_chime(
                            chime=body.get("chime") or "attention",
                            device=body.get("device"),
                            volume=body.get("volume"),
                            priority=body.get("priority") or "high",
                            interrupt=bool(body.get("interrupt", False)),
                            wait=bool(body.get("wait", False)),
                        )
                        self._send_json(200, res)
                    elif self.path == "/play":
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
                    elif self.path == "/generate":
                        res = daemon.service.generate_audio_file(
                            text=body.get("text") or "",
                            output_path=body.get("output_path"),
                            audio_format=body.get("format") or body.get("audio_format") or "wav",
                            profile=body.get("profile"),
                            voice_profile=body.get("voice_profile"),
                            voice=body.get("voice"),
                            speed=body.get("speed"),
                            language=body.get("language"),
                            instruct=body.get("instruct"),
                            voice_description=body.get("voice_description"),
                            ref_audio=body.get("ref_audio"),
                            ref_text=body.get("ref_text"),
                            quality_model=body.get("quality_model"),
                            chime=body.get("chime"),
                            clean_markdown=bool(body.get("clean_markdown", False)),
                            play=bool(body.get("play", False)),
                            wait=bool(body.get("wait", False)),
                            allow_fallback=bool(body.get("allow_fallback", False)),
                        )
                        self._send_json(200, res)
                    elif self.path == "/stop":
                        res = daemon.service.player.stop(clear_queue=bool(body.get("clear_queue", True)))
                        self._send_json(200, res)
                    elif self.path == "/unload":
                        res = daemon.service.qwen_engine.unload()
                        self._send_json(200, res)
                    elif self.path == "/shutdown":
                        self._send_json(200, {"status": "shutting_down"})
                        threading.Thread(target=daemon.shutdown, daemon=True).start()
                    elif self.path == "/v1/audio/speech":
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
                except Exception as exc:
                    self._send_json(500, {"status": "error", "error": str(exc)})

        return Handler

    def serve_forever(self) -> None:
        self._httpd = ThreadingHTTPServer((self.host, self.port), self._build_handler())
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
        try:
            from .roshi_ecosystem import register_async

            register_async(
                server_id="roshi-speech-mcp",
                name="Roshi's Speech MCP",
                blurb="100% local speech output, chimes, Kokoro-82M / Magpie / Qwen3-TTS, and trigger daemon.",
                local_hostname="roshi.speech.local",
                port=actual_port,
                bind_host=self.host,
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
