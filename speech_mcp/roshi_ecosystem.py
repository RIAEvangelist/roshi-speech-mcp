"""Zero-dependency Roshi / TWiN ecosystem discovery & Server/Model Manager integration.

Behavior:
  - Automatically detects if `roshi-server-manager-mcp` (https://roshi.servers.local) is running and
    self-registers this MCP's service, port, and canonical `https://roshi.<service>.local` URL.
  - Uses `ProxyHandler({})` and trusts `~/.roshi-server-manager-mcp/certs/roshi-local-ca.crt` (when
    present) so `.local` HTTPS calls bypass system HTTP proxies cleanly across OSes.
  - Falls back silently to internal loopback HTTP only when `https://roshi.<service>.local` is
    unreachable on a fresh host without Server Manager TLS.
  - If the user opts NOT to install `roshi-server-manager-mcp` (or `roshi-model-manager-mcp` /
    sibling Roshi MCPs), degrades gracefully with zero errors and continues standalone.
"""

from __future__ import annotations

import json
import os
import ssl
import threading
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

SERVER_MANAGER_URL = os.environ.get("ROSHI_SERVER_MANAGER_URL", "https://roshi.servers.local").rstrip("/")
MODEL_MANAGER_URL = os.environ.get("ROSHI_MODEL_MANAGER_URL", "https://roshi.models.local").rstrip("/")
SPEECH_DAEMON_URL = os.environ.get("ROSHI_SPEECH_DAEMON_URL", "https://roshi.speech.local").rstrip("/")
AGENT_BOARD_URL = os.environ.get("ROSHI_AGENT_BOARD_URL", "https://roshi.board.local").rstrip("/")
ENVIRONMENT_URL = os.environ.get("ROSHI_ENVIRONMENT_URL", "https://roshi.env.local").rstrip("/")
TRANSCRIPTION_URL = os.environ.get("ROSHI_TRANSCRIPTION_URL", "https://roshi.transcription.local").rstrip("/")

ROSHI_LOCAL_CA_PATH = Path.home() / ".roshi-server-manager-mcp" / "certs" / "roshi-local-ca.crt"

_INTERNAL_FALLBACK_PORTS: dict[str, int] = {
    "roshi.servers.local": 8790,
    "roshi.models.local": 8780,
    "roshi.board.local": 8785,
    "roshi.speech.local": 8765,
    "roshi.env.local": 8795,
    "roshi.transcription.local": 8791,
    "roshi.onelegal.local": 8794,
}

_LOCAL_OPENER_CACHE: tuple[float | None, urllib.request.OpenerDirector] | None = None


def _build_local_ssl_context() -> ssl.SSLContext:
    ctx = ssl.create_default_context()
    if ROSHI_LOCAL_CA_PATH.exists():
        try:
            ctx.load_verify_locations(cafile=str(ROSHI_LOCAL_CA_PATH))
        except Exception:
            pass
    return ctx


def get_local_opener() -> urllib.request.OpenerDirector:
    """Return a proxy-bypassing urllib opener trusting Roshi's local CA cert when present."""
    global _LOCAL_OPENER_CACHE
    try:
        mtime: float | None = ROSHI_LOCAL_CA_PATH.stat().st_mtime if ROSHI_LOCAL_CA_PATH.exists() else None
    except OSError:
        mtime = None
    if _LOCAL_OPENER_CACHE is None or _LOCAL_OPENER_CACHE[0] != mtime:
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({}),
            urllib.request.HTTPSHandler(context=_build_local_ssl_context()),
        )
        _LOCAL_OPENER_CACHE = (mtime, opener)
    return _LOCAL_OPENER_CACHE[1]


# Backwards-compatible alias
_LOCAL_OPENER = get_local_opener()

CANONICAL_HOSTNAMES: dict[str, str] = {
    "roshi-server-manager-mcp": "roshi.servers.local",
    "roshi-model-manager-mcp": "roshi.models.local",
    "roshi-agent-board-mcp": "roshi.board.local",
    "roshi-speech-mcp": "roshi.speech.local",
    "roshi-environment-mcp": "roshi.env.local",
    "roshi-recorder-mcp": "roshi.recorder.local",
    "roshi-signal-mcp": "roshi.signal.local",
    "roshi-google-chat-mcp": "roshi.chat.local",
    "roshi-google-messages-mcp": "roshi.messages.local",
    "roshi-transcription-mcp": "roshi.transcription.local",
    "roshi-one-legal-mcp": "roshi.onelegal.local",
}


def _fallback_loopback_url(url: str) -> str | None:
    """Return silent internal loopback HTTP fallback URL for canonical https://roshi.*.local URLs."""
    parsed = urllib.parse.urlparse(url)
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https" or host not in _INTERNAL_FALLBACK_PORTS:
        return None
    port = _INTERNAL_FALLBACK_PORTS[host]
    path = parsed.path or ""
    query = f"?{parsed.query}" if parsed.query else ""
    return f"http://127.0.0.1:{port}{path}{query}"


def _http_json(method: str, url: str, payload: dict[str, Any] | None = None, timeout: float = 0.6) -> dict[str, Any] | None:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"Content-Type": "application/json"} if data is not None else {}
    opener = get_local_opener()
    urls = [url]
    fallback = _fallback_loopback_url(url)
    if fallback:
        urls.append(fallback)
    for target in urls:
        req = urllib.request.Request(target, data=data, headers=headers, method=method)
        try:
            with opener.open(req, timeout=timeout) as resp:
                if 200 <= resp.status < 300:
                    return json.loads(resp.read().decode("utf-8"))
        except Exception:
            continue
    return None


def is_server_manager_running() -> bool:
    res = _http_json("GET", f"{SERVER_MANAGER_URL}/api/v1/health", timeout=0.45)
    return bool(isinstance(res, dict) and res.get("status") == "ok")


def is_model_manager_running() -> bool:
    res = _http_json("GET", f"{MODEL_MANAGER_URL}/api/v1/health", timeout=0.45)
    return bool(isinstance(res, dict) and res.get("status") == "ok")


def is_agent_board_running() -> bool:
    res = _http_json("GET", f"{AGENT_BOARD_URL}/api/health", timeout=0.45)
    return bool(isinstance(res, dict) and (res.get("status") == "ok" or res.get("ok") is True))


def is_transcription_mcp_running() -> bool:
    res = _http_json("GET", f"{TRANSCRIPTION_URL}/api/v1/health", timeout=0.45)
    return bool(isinstance(res, dict) and res.get("status") == "ok")


def get_model_manager_status(*, force: bool = False) -> dict[str, Any] | None:
    """Fetch live GPU/VRAM hardware & running instances from Roshi's Model Manager if online."""
    suffix = "?force=1" if force else ""
    res = _http_json("GET", f"{MODEL_MANAGER_URL}/api/v1/status{suffix}", timeout=0.9)
    return res if isinstance(res, dict) and res.get("status") == "ok" else None


def get_model_manager_leases() -> list[dict[str, Any]]:
    res = _http_json("GET", f"{MODEL_MANAGER_URL}/api/v1/leases", timeout=0.75)
    if isinstance(res, dict) and isinstance(res.get("leases"), list):
        return list(res["leases"])
    return []


def register_external_tts_model(
    *,
    model_name: str,
    pid: int | None,
    vram_mb: int = 0,
    ram_mb: int = 0,
) -> dict[str, Any] | None:
    """Notify Roshi's Model Manager of a warm TTS model holding GPU VRAM."""
    if not is_model_manager_running():
        return None
    return _http_json(
        "POST",
        f"{MODEL_MANAGER_URL}/api/v1/external/register",
        payload={
            "owner": "roshi-speech-mcp",
            "model_name": model_name,
            "modality": "tts",
            "pid": pid,
            "endpoint_url": SPEECH_DAEMON_URL,
            "vram_mb": int(vram_mb),
            "ram_mb": int(ram_mb),
        },
        timeout=1.2,
    )


def request_model_manager_reclaim(
    *,
    unload_managed: bool = True,
    unload_ollama: bool = True,
    dry_run: bool = True,
) -> dict[str, Any] | None:
    """Preview or run VRAM reclamation via Roshi's Model Manager."""
    if not is_model_manager_running():
        return None
    return _http_json(
        "POST",
        f"{MODEL_MANAGER_URL}/api/v1/vram/reclaim",
        payload={
            "unload_managed": unload_managed,
            "unload_ollama": unload_ollama,
            "dry_run": dry_run,
            "actor": "roshi-speech-mcp",
        },
        timeout=8.0,
    )


def stop_model_manager_instance(instance_id: str, *, force: bool = False) -> dict[str, Any] | None:
    if not is_model_manager_running():
        return None
    return _http_json(
        "POST",
        f"{MODEL_MANAGER_URL}/api/v1/models/stop",
        payload={"instance_id": instance_id, "reason": "speech_studio_vram", "force": force},
        timeout=5.0,
    )


def publish_agent_board_event(
    *,
    subject: str,
    body: str,
    topic: str = "ecosystem.event",
    channel_name: str = "announcements",
    priority: str = "normal",
) -> dict[str, Any]:
    """Publish a cross-AI/cross-project/cross-machine event to Roshi's Agent Board when running."""
    if not is_agent_board_running():
        return {"published": False, "agent_board_online": False, "opted_out_ok": True}
    res = _http_json(
        "POST",
        f"{AGENT_BOARD_URL}/api/messages",
        payload={
            "scope": "channel",
            "channel_name": channel_name,
            "topic": topic,
            "priority": priority,
            "subject": subject,
            "body": body,
        },
        timeout=1.2,
    )
    return {"published": bool(res), "agent_board_online": True, "url": AGENT_BOARD_URL, "local_hostname": "roshi.board.local"}


def is_sibling_installed(plugin_name: str) -> bool:
    return (Path.home() / ".gemini" / "config" / "plugins" / plugin_name).exists()


def register_with_server_manager(
    *,
    server_id: str,
    name: str,
    blurb: str,
    local_hostname: str,
    port: int | None = None,
    bind_host: str = "127.0.0.1",
    expected_exposure: str = "local_only",
    category: str = "mcp",
    avatar_preset: str = "mcp-bridge",
    health_url: str = "",
    tags: list[str] | None = None,
) -> dict[str, Any]:
    """Self-register this Roshi MCP with `roshi-server-manager-mcp` when present; no-op cleanly if absent."""
    canonical_url = f"https://{local_hostname}"
    if not is_server_manager_running():
        return {
            "registered": False,
            "server_manager_online": False,
            "opted_out_ok": True,
            "url": canonical_url,
            "local_hostname": local_hostname,
            "recommendation": (
                "Optional: install roshi-server-manager-mcp for centralized server/port management, "
                f"{canonical_url} hostname routing, traffic monitoring, and Keisaku security alerts. "
                "Continuing standalone without it."
            ),
        }

    eff_health = health_url or (f"{canonical_url}/health" if port else "")
    payload: dict[str, Any] = {
        "server_id": server_id,
        "name": name,
        "blurb": blurb,
        "local_hostname": local_hostname,
        "port": port,
        "bind_host": bind_host,
        "expected_exposure": expected_exposure,
        "category": category,
        "avatar_kind": "preset",
        "avatar_value": avatar_preset,
        "health_url": eff_health,
        "tags": list(tags or ["roshi-mcp", "twin"]),
        "managed": False,
        "allow_port_conflict": True,
    }
    res = _http_json("POST", f"{SERVER_MANAGER_URL}/api/v1/servers", payload=payload, timeout=1.2)
    return {
        "registered": bool(res and res.get("status") == "ok"),
        "server_manager_online": True,
        "server_manager_url": SERVER_MANAGER_URL,
        "url": canonical_url,
        "local_hostname": local_hostname,
    }


def register_async(**kwargs: Any) -> None:
    """Fire-and-forget registration on startup so MCP handshake is never delayed."""
    threading.Thread(
        target=lambda: register_with_server_manager(**kwargs),
        daemon=True,
        name=f"roshi-reg-{kwargs.get('server_id', 'mcp')}",
    ).start()


def ecosystem_status(
    *,
    server_id: str,
    name: str,
    blurb: str,
    local_hostname: str,
    port: int | None = None,
    category: str = "mcp",
    avatar_preset: str = "mcp-bridge",
    health_url: str = "",
    uses_local_models: bool = False,
    preferred_siblings: tuple[str, ...] = (),
) -> dict[str, Any]:
    """Return unified Roshi / TWiN ecosystem connectivity & graceful recommendations."""
    sm = register_with_server_manager(
        server_id=server_id,
        name=name,
        blurb=blurb,
        local_hostname=local_hostname,
        port=port,
        category=category,
        avatar_preset=avatar_preset,
        health_url=health_url,
    )
    ab_up = is_agent_board_running()
    out: dict[str, Any] = {
        "url": f"https://{local_hostname}",
        "local_hostname": local_hostname,
        "server_manager": sm,
        "agent_board": {
            "online": ab_up,
            "installed": ab_up or is_sibling_installed("roshi-agent-board-mcp"),
            "url": AGENT_BOARD_URL,
            "local_hostname": "roshi.board.local",
            "recommendation": (
                ""
                if ab_up
                else "Optional: install/start roshi-agent-board-mcp (https://roshi.board.local) for cross-AI, cross-project, and Git-synced cross-machine/team messaging & handoffs."
            ),
        },
    }
    if uses_local_models:
        mm_up = is_model_manager_running()
        out["model_manager"] = {
            "online": mm_up,
            "installed": mm_up or is_sibling_installed("roshi-model-manager-mcp"),
            "url": MODEL_MANAGER_URL,
            "local_hostname": "roshi.models.local",
            "recommendation": (
                ""
                if mm_up
                else "Optional: install/start roshi-model-manager-mcp for shared GPU VRAM leases and local model reuse."
            ),
        }
    if preferred_siblings:
        out["preferred_siblings"] = {
            sib: {
                "installed": is_sibling_installed(sib),
                "local_hostname": CANONICAL_HOSTNAMES.get(sib, ""),
            }
            for sib in preferred_siblings
        }
    return out
