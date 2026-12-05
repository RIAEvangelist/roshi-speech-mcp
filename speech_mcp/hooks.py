"""Antigravity lifecycle hook handler, plugin hooks.json configurator, and external trigger snippets."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

from .config import ConfigStore, _atomic_write_json, get_inbox_dir
from .daemon import try_dispatch_to_daemon

DEFAULT_HOOK_EVENTS = ["ask_question", "stop_done", "stop_error", "stop_limit"]
ALL_HOOK_EVENTS = ["ask_question", "tool_error", "stop_done", "stop_error", "stop_limit"]


def _spawn_nonblocking_notify(
    event_type: str,
    message: str,
    *,
    profile: str,
    voice: str = "",
    chime_only: bool = False,
) -> None:
    """Trigger speech asynchronously so Antigravity hooks return in <50ms and never block the agent."""
    payload: dict[str, Any] = {
        "event_type": event_type,
        "message": message,
        "profile": profile,
        "wait": False,
        "chime_only": chime_only,
    }
    if voice:
        payload["voice"] = voice

    # Fast path: warm local daemon (typically <25ms HTTP round-trip since wait=False!)
    res = try_dispatch_to_daemon("/notify", payload, timeout=0.6)
    if res is not None:
        return

    # Fallback path: spawn a detached background CLI call
    cmd = [
        sys.executable,
        "-m",
        "speech_mcp.cli",
        "notify",
        event_type,
        message,
        "--profile",
        profile,
    ]
    if voice:
        cmd.extend(["--voice", voice])
    if chime_only:
        cmd.append("--chime-only")

    env = dict(os.environ)
    repo_root = str(Path(__file__).resolve().parent.parent)
    existing_pp = env.get("PYTHONPATH", "")
    if repo_root not in existing_pp.split(os.pathsep):
        env["PYTHONPATH"] = repo_root + (os.pathsep + existing_pp if existing_pp else "")

    popen_kwargs: dict[str, Any] = {
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.DEVNULL,
        "stderr": subprocess.DEVNULL,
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
    try:
        subprocess.Popen(cmd, **popen_kwargs)
    except Exception:
        pass


def handle_hook_payload(payload: dict[str, Any], *, config: ConfigStore | None = None) -> dict[str, Any]:
    """Process an Antigravity hook JSON event and return the required hook stdout JSON immediately."""
    cfg = config or ConfigStore()
    settings = cfg.load_settings()
    event_name = str(payload.get("hookEventName") or "")

    # Always return a safe non-blocking hook response
    response: dict[str, Any] = {"decision": "allow"} if event_name == "PreToolUse" else {}

    if not settings.hook_enabled or settings.muted:
        return response

    enabled_events = set(settings.hook_events or DEFAULT_HOOK_EVENTS)
    profile = settings.hook_profile or "fast"
    voice = settings.hook_voice or ""
    chime_only = not bool(settings.hook_chime)

    if event_name == "PreToolUse":
        tool_call = payload.get("toolCall") or {}
        tool_name = str(tool_call.get("name") or "")
        if tool_name == "ask_question" and "ask_question" in enabled_events:
            args = tool_call.get("args") or {}
            questions = args.get("questions") or []
            q_text = ""
            if isinstance(questions, list) and questions and isinstance(questions[0], dict):
                q_text = str(questions[0].get("question") or "").strip()
            msg = f"I have a question for you. {q_text}" if q_text else "Hey Roshi, I need your input on a question."
            _spawn_nonblocking_notify("question", msg[:240], profile=profile, voice=voice)

    elif event_name == "PostToolUse":
        err = str(payload.get("error") or "").strip()
        tool_name = str((payload.get("toolCall") or {}).get("name") or "a tool")
        if err and "tool_error" in enabled_events:
            _spawn_nonblocking_notify(
                "warning",
                f"Tool {tool_name} ran into an error.",
                profile=profile,
                voice=voice,
            )

    elif event_name == "Stop":
        reason = str(payload.get("terminationReason") or "")
        fully_idle = bool(payload.get("fullyIdle", True))
        if reason == "ERROR" and "stop_error" in enabled_events:
            _spawn_nonblocking_notify(
                "error",
                "The task hit an error and needs your attention.",
                profile=profile,
                voice=voice,
            )
        elif reason in ("MAX_INVOCATIONS", "MAX_FORCED_INVOCATIONS", "MAX_TOKEN_BUDGET_EXCEEDED") and "stop_limit" in enabled_events:
            _spawn_nonblocking_notify(
                "attention",
                "I paused at the execution limit and need your attention.",
                profile=profile,
                voice=voice,
            )
        elif reason == "NO_TOOL_CALL" and fully_idle and "stop_done" in enabled_events:
            _spawn_nonblocking_notify(
                "done",
                "All done and ready for you.",
                profile=profile,
                voice=voice,
                chime_only=chime_only and False,
            )

    return response


def handle_hook_stdin() -> int:
    """CLI entrypoint for Antigravity hooks.json: reads stdin JSON, triggers speech async, prints valid JSON."""
    raw = sys.stdin.read()
    try:
        payload = json.loads(raw) if raw.strip() else {}
    except Exception:
        payload = {}
    out = handle_hook_payload(payload if isinstance(payload, dict) else {})
    sys.stdout.write(json.dumps(out) + "\n")
    sys.stdout.flush()
    return 0


def build_antigravity_hooks_json(enabled: bool = True) -> dict[str, Any]:
    """Generate a valid Antigravity plugin hooks.json payload."""
    cmd = "python run_hook.py"
    return {
        "roshi-speech-attention": {
            "enabled": enabled,
            "PreToolUse": [
                {
                    "matcher": "ask_question",
                    "hooks": [{"type": "command", "command": cmd, "timeout": 5}],
                }
            ],
            "PostToolUse": [
                {
                    "matcher": "*",
                    "hooks": [{"type": "command", "command": cmd, "timeout": 5}],
                }
            ],
            "Stop": [
                {"type": "command", "command": cmd, "timeout": 5}
            ],
        }
    }


def write_plugin_hooks_file(plugin_dir: Path, enabled: bool = True) -> Path:
    hooks_path = plugin_dir / "hooks.json"
    _atomic_write_json(hooks_path, build_antigravity_hooks_json(enabled=enabled))
    return hooks_path


def get_external_trigger_snippets(config: ConfigStore | None = None) -> dict[str, Any]:
    """Return copy-pasteable trigger commands for Recorder MCP, Signal MCP, PowerShell, curl, OpenAI apps, and drop-folder."""
    cfg = config or ConfigStore()
    settings = cfg.load_settings()
    base_url = f"http://{settings.daemon_host}:{settings.daemon_port}"
    inbox = str(get_inbox_dir())
    plugin_root = Path.home() / ".gemini" / "config" / "plugins" / "roshi-speech-mcp"
    tool_ps1 = str(plugin_root / "speech-tool.ps1")

    return {
        "daemon_url": base_url,
        "inbox_dir": inbox,
        "powershell_cli": f'& "{tool_ps1}" notify attention "Build finished and needs your review"',
        "powershell_http": (
            f'Invoke-RestMethod -Uri "{base_url}/notify" -Method Post -ContentType "application/json" '
            '-Body \'{"event_type":"attention","message":"Hey Roshi, your script needs attention."}\''
        ),
        "curl_http": (
            f'curl -s -X POST {base_url}/speak -H "Content-Type: application/json" '
            '-d \'{"text":"Deployment complete.","profile":"fast","chime":"done"}\''
        ),
        "openai_compatible_tts": {
            "base_url": f"{base_url}/v1",
            "endpoint": f"{base_url}/v1/audio/speech",
            "models": {"fast": "tts-1 (Kokoro-82M)", "quality": "tts-1-hd (Qwen3-TTS GPU)"},
        },
        "drop_folder_example": (
            f'Set-Content -Path "{inbox}\\alert.txt" -Value "Backup completed successfully."'
        ),
        "recorder_mcp_watch_rule_command": (
            f'powershell -NoProfile -File "{tool_ps1}" notify attention '
            '"New Google Recorder note: {title}"'
        ),
        "signal_mcp_watch_rule_command": (
            f'powershell -NoProfile -File "{tool_ps1}" notify attention '
            '"New Signal message from {sender}: {preview}"'
        ),
    }
