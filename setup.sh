#!/usr/bin/env bash
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
INSTALL_PLUGIN=0
SKIP_FAST=0
INSTALL_QUALITY=0
START_DAEMON=0

for arg in "$@"; do
  case "$arg" in
    --install-plugin) INSTALL_PLUGIN=1 ;;
    --skip-fast-models) SKIP_FAST=1 ;;
    --install-quality) INSTALL_QUALITY=1 ;;
    --start-daemon) START_DAEMON=1 ;;
  esac
done

echo "==> Checking Python..."
PY="$(command -v python3 || command -v python)"
echo "    Found: $PY"

if [[ "$INSTALL_PLUGIN" -eq 1 ]]; then
  TARGET="$HOME/.gemini/config/plugins/roshi-speech-mcp"
  echo "==> Installing Roshi's Speech MCP plugin to $TARGET ..."
  mkdir -p "$TARGET"
  for item in plugin.json mcp_config.json hooks.json pyproject.toml README.md LICENSE bootstrap_mcp.py run_mcp.py run_hook.py setup.ps1 setup.sh speech-tool.ps1 assets rules skills speech_mcp; do
    if [[ -e "$REPO_ROOT/$item" ]]; then
      rm -rf "$TARGET/$item"
      cp -R "$REPO_ROOT/$item" "$TARGET/$item"
    fi
  done
  find "$TARGET" -type d -name "__pycache__" -exec rm -rf {} + 2>/dev/null || true
  echo "    Plugin installed!"
fi

VENV_DIR="$HOME/.cache/roshi-speech-mcp/venv"
echo "==> Pre-warming Python environment at $VENV_DIR ..."
if [[ ! -x "$VENV_DIR/bin/python" ]]; then
  "$PY" -m venv "$VENV_DIR"
fi
VENV_PY="$VENV_DIR/bin/python"
"$VENV_PY" -m pip install --quiet --upgrade pip
"$VENV_PY" -m pip install --quiet "mcp>=2.0.0" "kokoro-onnx>=0.4.9" "sounddevice>=0.5.0" "soundfile>=0.12.0" "imageio-ffmpeg>=0.5.1" "numpy>=2.0.0"
printf "ok\n" > "$VENV_DIR/.deps_ready_v1"

export PYTHONPATH="$REPO_ROOT:${PYTHONPATH:-}"
if [[ "$SKIP_FAST" -eq 0 ]]; then
  echo "==> Downloading fast Kokoro-82M ONNX models..."
  "$VENV_PY" -m speech_mcp.cli setup --profile fast >/dev/null
fi
if [[ "$INSTALL_QUALITY" -eq 1 ]]; then
  echo "==> Setting up high-quality Qwen3-TTS venv..."
  "$VENV_PY" -m speech_mcp.cli setup --profile quality
fi
if [[ "$START_DAEMON" -eq 1 ]]; then
  echo "==> Starting local trigger daemon..."
  "$VENV_PY" -m speech_mcp.cli daemon-start
fi

echo "All set! Try: PYTHONPATH=\"$REPO_ROOT\" \"$VENV_PY\" -m speech_mcp.cli speak \"Hello from Roshi's Speech MCP\""
