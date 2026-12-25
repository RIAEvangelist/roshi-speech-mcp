<!-- mcp-name: io.github.RIAEvangelist/roshi-speech-mcp -->

<p align="center">
  <a href="https://riaevangelist.github.io/roshi-speech-mcp/"><img src="assets/roshi-speech-mcp-header.png" alt="Roshi's Speech MCP — Roshi meditating in a warm acoustic voice studio with glowing speaker medallion and soundwaves" width="100%"></a>
</p>

<h1 align="center">Roshi's Speech MCP</h1>

<p align="center">
  <strong>100% Local Fast &amp; High-Quality Speech Output, Audio Generation &amp; Trigger Daemon</strong><br>
  Hermes · Antigravity · Claude Code · OpenAI Codex · VS Code / Copilot · Open MCP 2.x Server · Standalone CLI · OpenAI-Compatible Local TTS API
</p>

<p align="center">
  <a href="https://riaevangelist.github.io/roshi-speech-mcp/"><strong>Documentation Site</strong></a> ·
  <a href="https://riaevangelist.github.io/roshi-speech-mcp/engines.html">Engines &amp; Samples</a> ·
  <a href="https://riaevangelist.github.io/roshi-speech-mcp/triggers.html">Triggers &amp; Hooks</a> ·
  <a href="https://riaevangelist.github.io/roshi-speech-mcp/tools.html">13 MCP Tools</a> ·
  <a href="https://riaevangelist.github.io/roshi-speech-mcp/cli.html">CLI &amp; Setup</a> ·
  <a href="https://github.com/RIAEvangelist/roshi-speech-mcp"><strong>GitHub Repository</strong></a>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/version-0.2.2-d4a853?style=flat-square" alt="Version 0.2.2">
  <img src="https://img.shields.io/badge/python-%3E%3D3.10-38bdf8?style=flat-square&logo=python&logoColor=white" alt="Python >=3.10">
  <img src="https://img.shields.io/badge/MCP-2.x%20stdio%20%2B%20HTTP-0ea5e9?style=flat-square" alt="MCP 2.x stdio + HTTP">
  <img src="https://img.shields.io/badge/hosts-Hermes%20%7C%20Antigravity%20%7C%20Claude%20%7C%20Codex%20%7C%20VS%20Code-1e293b?style=flat-square" alt="Hermes | Antigravity | Claude | Codex | VS Code">
  <img src="https://img.shields.io/badge/platforms-Windows%20%7C%20macOS%20%7C%20Linux-334155?style=flat-square" alt="Windows | macOS | Linux">
  <img src="https://img.shields.io/badge/license-MIT-22c55e?style=flat-square" alt="MIT License">
  <a href="https://pypi.org/project/roshi-speech-mcp/"><img src="https://img.shields.io/pypi/v/roshi-speech-mcp?color=00897B&label=PyPI" alt="PyPI"></a>
  <a href="https://registry.modelcontextprotocol.io/v0.1/servers?search=io.github.RIAEvangelist/roshi-speech-mcp"><img src="https://img.shields.io/badge/MCP%20Registry-listed-38bdf8" alt="Official MCP Registry"></a>
</p>

<p align="center">
  <strong>Directories &amp; Registries:</strong>
  <a href="https://pypi.org/project/roshi-speech-mcp/"><strong>PyPI</strong></a> ·
  <a href="https://registry.modelcontextprotocol.io/v0.1/servers?search=io.github.RIAEvangelist/roshi-speech-mcp"><strong>Official MCP Registry</strong></a> ·
  <a href="https://glama.ai/mcp/servers/@RIAEvangelist/roshi-speech-mcp"><strong>Glama Directory</strong></a>
</p>

<p align="center">
  <a href="https://glama.ai/mcp/servers/@RIAEvangelist/roshi-speech-mcp">
    <img width="380" height="200" src="https://glama.ai/mcp/servers/@RIAEvangelist/roshi-speech-mcp/badge" alt="Roshi's Speech MCP on Glama" />
  </a>
</p>

> **100% Local-First Software:** Installed and run locally on **your own machine, device, or private server** — never a cloud SaaS. All data, vaults, and credentials remain on hardware you control (defaults to `local_only`; optional Bearer-authenticated Intranet/LAN hosting is opt-in).

---

## Why Roshi's Speech MCP?

Give Antigravity, your scripts, watch rules, and automations a **100% local voice** — so your system can speak to you when builds finish, when an agent needs your attention, or when a Recorder/Signal event arrives, **without** cloud TTS APIs, latency spikes, or overlapping chaotic audio.

Just like **Roshi's Transcription MCP**, you get **fast**, **native CUDA C++**, and **expressive high-quality** local tiers side by side:

| Profile | Engine | Hardware | Speed / Footprint | Best For |
|---|---|---|---|---|
| **`instant`** | OS Native (`System.Speech` SAPI / `say` / `espeak-ng`) | Any CPU | ~50 ms · 0 downloads | Guaranteed offline safety fallback |
| **`fast`** *(default)* | **Kokoro-82M (`kokoro-onnx`)** | CPU or GPU | ~80–600 ms warm · ~350 MB | Crisp, natural everyday updates, attention hooks, 50+ voices & **voice blending** (`af_heart:0.6+am_michael:0.4`) |
| **`magpie`** | **NVIDIA Magpie TTS 357M (`NeMo-Speech.cpp` + NanoCodec)** | NVIDIA GPU (CUDA C++) / CPU | Fast native C++ · ~600 MB GGUF | Zero-Python native GPU voices (`Aria`, `Jason`, `John`, `Leo`, `Sofia`) across 12 languages — shares the exact same `nemo-speech` runtime as **Roshi's Transcription MCP** |
| **`quality`** | **Qwen3-TTS (`1.7B` / `0.6B` CustomVoice)** | NVIDIA GPU (CUDA) | ~1–3s warm on RTX GPU · isolated venv | Expressive studio-grade speech with **natural-language style/emotion instructions** (`instruct`) |
| **`design`** | **Qwen3-TTS (`1.7B-VoiceDesign`)** | NVIDIA GPU (CUDA) | ~1–3s warm on RTX GPU | Invent any custom voice from a plain-English description |
| **`clone`** | **Qwen3-TTS (`1.7B-Base` / `0.6B-Base`)** | NVIDIA GPU (CUDA) | ~1–3s warm on RTX GPU | 3-second zero-shot voice cloning from any local audio clip |

---

## Triggered by Anything (One Clean Non-Overlapping Speaker Queue)

<p align="center">
  <img src="https://raw.githubusercontent.com/RIAEvangelist/roshi-speech-mcp/main/assets/roshi-spoken-briefing.png" alt="Roshi listening hands-free over tea as his computer delivers a glowing local spoken briefing and chime notification" width="100%">
</p>

1. **MCP Tools** (`speak`, `notify`, `generate_audio`, `play_audio`, `stop_speaking`, `manage_voice_profiles`, `manage_settings`, `manage_trigger_daemon`, `manage_hooks`).
2. **Antigravity Lifecycle Hooks** (`hooks.json` + `run_hook.py`): Non-blocking spoken alerts when Antigravity asks a question (`ask_question`), hits an error, pauses at a limit, or finishes a turn. Toggle anytime with `manage_hooks(action="enable"|"disable")`.
3. **Warm Local Trigger Daemon (`https://roshi.speech.local`)**:
   - Keeps models warm in memory and serializes audio from all callers into one priority queue (with `interrupt=True`, quiet hours, mute toggle, and cooldown deduplication).
   - `POST /speak`, `POST /notify`, `POST /chime`, `POST /play`, `POST /generate`, `POST /stop`, `GET /health`.
   - **OpenAI-Compatible `POST /v1/audio/speech`** (`tts-1` -> Kokoro fast; `tts-1-hd` -> Qwen3-TTS quality) so Open WebUI, Home Assistant, n8n, or any OpenAI TTS client works 100% locally.
4. **Drop-Folder Inbox Watcher (`~/RoshiSpeech/inbox/`)**: Drop any `.txt` or `.json` file from a batch script, cron job, or external automation and the daemon speaks it immediately.
5. **Cross-MCP Integration**: Plug `speech-tool.ps1 notify attention "..."` directly into **Roshi's Recorder MCP** or **Roshi's Signal MCP** watch rules.

---

## Quick Setup (Windows)

```powershell
# Install plugin into ~/.gemini/config/plugins/roshi-speech-mcp + download fast Kokoro-82M models + start trigger daemon
.\setup.ps1 -InstallPlugin -StartDaemon

# Also install isolated CUDA GPU venv for high-quality Qwen3-TTS
.\setup.ps1 -InstallPlugin -InstallQuality -PreloadQwenModel 1.7b-custom -StartDaemon
```

### Quick CLI Examples

```powershell
# Speak immediately (fast Kokoro-82M)
.\speech-tool.ps1 speak "Hey Roshi, the deployment succeeded." --chime done

# Native CUDA C++ NVIDIA Magpie 357M (NeMo-Speech.cpp)
.\speech-tool.ps1 speak "Morning briefing ready via NVIDIA Magpie." --profile magpie --voice Aria --speed 1.05

# Voice blending (Kokoro-82M)
.\speech-tool.ps1 speak "Blending two Kokoro voices." --voice "af_heart:0.6+am_michael:0.4"

# Attention notification
.\speech-tool.ps1 notify attention "Antigravity needs your input."

# High-quality GPU narration with style instruction
.\speech-tool.ps1 generate "Welcome to your morning briefing." --profile quality --voice Ryan --instruct "Speak warmly and calmly like a studio narrator" --out "$HOME\RoshiSpeech\briefing.wav" --play

# Trigger over local HTTPS from any script
Invoke-RestMethod -Uri "https://roshi.speech.local/notify" -Method Post -ContentType "application/json" -Body '{"event_type":"done","message":"Tests passed!"}'

# Local-Only / Intranet (LAN) hosting controls
roshi-speech-cli hosting status
roshi-speech-cli hosting enable-intranet
roshi-speech-cli hosting rotate-token
roshi-speech-cli hosting disable-intranet
```

## Local-Only & Opt-In Intranet (LAN) Hosting (`https://roshi.speech.local/`)

- The Speech Trigger Daemon serves a live midnight-navy/gold/cyan **Voice Status & Hosting Dashboard** at `https://roshi.speech.local/`.
- Defaults strictly to **`local_only`**. Toggle **Intranet (LAN)** access from the dashboard card, via `manage_hosting(action="status"|"enable_intranet"|"disable_intranet"|"rotate_token")`, `GET/POST /api/v1/hosting`, or `roshi-speech-cli hosting ...`.
- Enabling Intranet auto-generates an `rsh_...` Bearer token at `~/.roshi-speech-mcp/hosting.json` (`0600` on POSIX), enforces Bearer auth on all non-loopback requests, syncs exposure policy with `https://roshi.servers.local/`, and keeps raw token reveal strictly loopback-only.

<!-- ROSHI-ECOSYSTEM-INTEGRATION -->
<!-- ROSHI-AGENT-BOARD-HERMES-V2 -->
## Roshi & TWiN Local MCP Ecosystem (`https://roshi.speech.local`)

- **First-Class Open-Source & Local AI Support:** Works out of the box with **Hermes**, **OpenClaw**, **goose**, **Cline**, **Continue**, **VS Code / GitHub Copilot**, **Ollama / local open-source stacks**, **Antigravity**, **Codex**, and **Claude Code** via standard `stdio` MCP (`bootstrap_mcp.py`) with zero vendor lock-in.
- **Canonical Local URL:** `https://roshi.speech.local` (internal daemon port 8765)
- **Server Manager Preference (`roshi-server-manager-mcp`):** Automatically detects and registers with `https://roshi.servers.local` whenever installed, and proceeds gracefully standalone if you opt not to install it.
- **Agent Board Preference (`roshi-agent-board-mcp`):** Prefers `https://roshi.board.local` (plus optional Git-backed sync boards) for all inter-task, inter-project, inter-agent, inter-system, and cross-machine/team communication, notifications, handoffs, and resource locks.
- **Local AI Models (`roshi-model-manager-mcp`):** Prefers `https://roshi.models.local` for shared GPU VRAM leases and local model reuse when installed; runs standalone if declined.
- **Preferred Sibling Roshi MCPs:** `roshi-server-manager-mcp`, `roshi-model-manager-mcp`, `roshi-agent-board-mcp`

### Multi-Host Install (Hermes · VS Code / GitHub Copilot · OpenClaw · goose · Antigravity · Codex · Claude Code)

- **Nous Research Hermes Agent** (`config.yaml`):
  ```yaml
  mcp_servers:
    roshi-speech-mcp:
      command: python
      args: ["bootstrap_mcp.py"]
  ```
- **VS Code / GitHub Copilot** (`.vscode/mcp.json` included in this repo):
  ```json
  {
    "servers": {
      "roshi-speech-mcp": {
        "type": "stdio",
        "command": "python",
        "args": ["bootstrap_mcp.py"]
      }
    }
  }
  ```
- **Official MCP Registry / GitHub MCP Registry / PyPI:** `io.github.RIAEvangelist/roshi-speech-mcp` (`pip install roshi-speech-mcp`)

---

## Accessibility & Internationalization (WAI-ARIA 1.2 + 10 Locales)

The documentation site and local status/intranet UI ([`site/app.js`](site/app.js), [`speech_mcp/hosting.py`](speech_mcp/hosting.py), [`speech_mcp/lan_share.py`](speech_mcp/lan_share.py)) provide accessible, localized interfaces:

- **WAI-ARIA 1.2 & Keyboard Ergonomics:** Semantic landmarks, skip-to-content navigation, accessible labels/status announcements, responsive mobile layouts, and keyboard focus management.
- **10 Languages with RTL Support (`Intl.Locale`):** Browser auto-detection and switcher support for `en`, `es`, `zh-Hans`, `hi`, `ar` (RTL `dir="rtl"`), `pt`, `fr`, `ja`, `ko`, `de`.

---

## The Wizard Nexus & Roshi Ecosystem

**Roshi's Speech MCP** (`v0.2.2`) is built by **RIAEvangelist (Roshi)** as part of **The Wizard Nexus (TWiN)** local-first AI speech output, TTS, and voice-workflow ecosystem:

- **The Wizard Nexus:** [https://thewizardnexus.com/](https://thewizardnexus.com/) | **Technology & Architecture:** [https://thewizardnexus.com/technology.html](https://thewizardnexus.com/technology.html)
- **Roshi MCP Environment & Storefront:** [https://roshi.thewizardnexus.com/](https://roshi.thewizardnexus.com/)
- **Companion TWiN Platforms:** **Redress** ([https://redress.thewizardnexus.com/](https://redress.thewizardnexus.com/)) | **Sentinel** ([https://sentinel.thewizardnexus.com/](https://sentinel.thewizardnexus.com/)) | **PreCrisis** ([https://precrisis.ai/](https://precrisis.ai/))
- **Documentation Site:** [https://riaevangelist.github.io/roshi-speech-mcp/](https://riaevangelist.github.io/roshi-speech-mcp/)

## License

MIT License. See [LICENSE](LICENSE). Commercial storefront and ecosystem information: [https://roshi.thewizardnexus.com/](https://roshi.thewizardnexus.com/).
