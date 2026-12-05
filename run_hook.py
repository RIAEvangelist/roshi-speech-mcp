"""Ultra-fast stdlib entrypoint for Antigravity lifecycle hooks (hooks.json).

Uses the cached roshi-speech-mcp venv if ready, otherwise handles stdin safely
and immediately without ever blocking or breaking the agent loop.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

PLUGIN_DIR = Path(__file__).resolve().parent


def _venv_python() -> Path | None:
    cache_root = Path(
        os.environ.get("SPEECH_MCP_VENV_DIR")
        or (Path.home() / ".cache" / "roshi-speech-mcp" / "venv")
    )
    py = cache_root / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
    return py if py.exists() else None


def main() -> int:
    raw = sys.stdin.read()
    py = _venv_python()
    env = dict(os.environ)
    existing_pp = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = str(PLUGIN_DIR) + (os.pathsep + existing_pp if existing_pp else "")

    if py is not None:
        proc = subprocess.run(
            [str(py), "-m", "speech_mcp.cli", "hook"],
            input=raw,
            text=True,
            encoding="utf-8",
            env=env,
        )
        return proc.returncode

    # Fallback if venv hasn't been initialized yet: run directly via stdlib-safe path
    sys.path.insert(0, str(PLUGIN_DIR))
    try:
        from speech_mcp.hooks import handle_hook_payload

        payload = json.loads(raw) if raw.strip() else {}
        out = handle_hook_payload(payload if isinstance(payload, dict) else {})
    except Exception:
        out = {}
    sys.stdout.write(json.dumps(out) + "\n")
    sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
