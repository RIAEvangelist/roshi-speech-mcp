---
name: roshi-speech-mcp
description: 100% local speech output, spoken attention notifications, and audio generation with fast (Kokoro-82M ONNX) and high-quality GPU (Qwen3-TTS 0.6B/1.7B with style instructions, Voice Design, and 3-second voice cloning) engines, procedural chimes, Antigravity attention hooks, and a local HTTP/OpenAI/drop-folder trigger daemon. Use when the user wants the system to speak aloud, notify them when tasks finish or need attention, generate local narration/audio files, clone or design a voice, or wire up external triggers.
---

# Roshi's Speech MCP

Connects Antigravity (and Codex, Claude Code, Claude Desktop, or any external script/app) to 100% local speech synthesis and non-overlapping speaker playback — zero cloud APIs, zero per-character billing, and both **fast** and **high-quality** local options.

## 1. Preflight & Engine Setup

- Call `speech_doctor(profile="fast")` (or `profile="all"`) to inspect audio devices, GPU, Kokoro-82M models, Qwen3-TTS GPU runtime, quiet-hours/mute status, and trigger daemon health.
- **Profiles (Speed vs. Quality)**:
  - `instant`: Zero-download OS speech (`System.Speech` SAPI / `say` / `espeak-ng`) — always available immediately as a safety fallback.
  - `fast` *(default for notifications, hooks & quick updates)*: **Kokoro-82M (`kokoro-onnx`)** — ultra-fast local ONNX neural voice (~80–250 ms warm), 50+ built-in voices, weighted voice blending (e.g. `af_heart:0.6+am_michael:0.4`), ~350 MB one-time download.
  - `magpie`: **NVIDIA Magpie TTS 357M (`NeMo-Speech.cpp` + NanoCodec)** — native CUDA C++ synthesis sharing the exact same `nemo-speech` runtime as **Roshi's Transcription MCP** (`Aria`, `Jason`, `John`, `Leo`, `Sofia`, 12 languages, zero Python/PyTorch overhead).
  - `quality`: **Qwen3-TTS (`1.7B` or `0.6B` CustomVoice on CUDA GPU)** — studio-grade expressive speech with natural-language style/emotion instructions (`instruct="Speak warmly and calmly"`).
  - `design`: **Qwen3-TTS (`1.7B-VoiceDesign`)** — invent a voice from a plain-English `voice_description`.
  - `clone`: **Qwen3-TTS (`1.7B-Base` / `0.6B-Base`)** — 3-second zero-shot voice cloning from any local `ref_audio` WAV/MP3 (+ optional `ref_text`).
- If any tool returns `status="missing_dependencies"`, alert the user and call `setup_dependencies(profile="fast")` or `setup_dependencies(profile="quality")` (installs Qwen3-TTS + CUDA PyTorch into an isolated `~/.cache/roshi-speech-mcp/venv-quality` so the base MCP stays light and fast).

## 2. Speak Aloud & Attention Notifications

- **Quick spoken updates**: Call `speak(text=..., profile="fast"|"quality"|"instant", voice=..., voice_profile="kit"|"kit-hq"|"narrator", chime="ping", priority="normal"|"high"|"urgent", interrupt=False)`.
- **System / agent attention alerts**: Call `notify(event_type="attention"|"question"|"done"|"success"|"error"|"alert"|"warning"|"progress", message=..., title=...)`.
  - Automatically pairs an event-appropriate procedural earcon chime with concise speech, respects quiet hours & mute settings, and deduplicates spam within the cooldown window.
- **Stop / VRAM cleanup**: Call `stop_speaking(clear_queue=True, unload_gpu=False)` to interrupt active speech or immediately release Qwen3-TTS VRAM.

## 3. Generate Audio Files (Narration, Briefings, Voice Cloning)

- Call `generate_audio(text=..., output_path=..., audio_format="wav"|"mp3"|"ogg"|"flac"|"m4a", profile="fast"|"quality"|"design"|"clone", voice=..., instruct=..., voice_description=..., ref_audio=..., ref_text=..., play=False)`.
- Default output directory is `~/RoshiSpeech/generated/` (outside source repositories).
- Save reusable personas or cloned voices with `manage_voice_profiles(action="save", name=..., ...)`.

## 4. Triggering From Other Systems (Daemon, Hooks, Watch Rules, Scripts)

- **Warm Local Trigger Daemon**: Call `manage_trigger_daemon(action="start")` to run the local trigger daemon (`https://roshi.speech.local`) + drop-folder inbox (`~/RoshiSpeech/inbox/`).
  - Keeps models warm in memory and serializes audio from every agent, hook, script, and MCP into one clean non-overlapping speaker queue.
  - Exposes `POST /speak`, `POST /notify`, `POST /chime`, `POST /play`, `POST /generate`, `POST /stop`, AND an **OpenAI-compatible `POST /v1/audio/speech`** endpoint (`model="tts-1"` -> Kokoro fast; `model="tts-1-hd"` -> Qwen3 quality).
  - Drop any `.txt` or `.json` file into `~/RoshiSpeech/inbox/` from any batch script, cron job, or automation to speak it immediately.
- **Automatic Antigravity Attention Hooks**: Call `manage_hooks(action="enable", events=["ask_question", "stop_done", "stop_error", "stop_limit"])` so Antigravity automatically chimes and speaks when it asks you a question, hits an error, or finishes a turn (non-blocking).
- **Cross-MCP Wiring**: Call `manage_trigger_daemon(action="snippets")` for drop-in trigger commands for **Roshi's Recorder MCP**, **Roshi's Signal MCP**, PowerShell, `curl`, and OpenAI-compatible clients.
- **Voice Status Dashboard & Local-Only / Intranet (LAN) Hosting**: Open `https://roshi.speech.local/` for live voice status and the one-click **Local Only / Intranet (LAN)** toggle, or call `manage_hosting(action="status"|"enable_intranet"|"disable_intranet"|"rotate_token")` (CLI: `roshi-speech-cli hosting ...`, HTTP: `GET/POST /api/v1/hosting`). Defaults strictly to `local_only`; Intranet enforces Bearer token auth on non-loopback requests, syncs to `https://roshi.servers.local/`, and keeps token reveal loopback-only.

<!-- ROSHI-ECOSYSTEM-INTEGRATION -->
<!-- ROSHI-AGENT-BOARD-HERMES-V2 -->
## Roshi / TWiN Ecosystem & Hostname (`https://roshi.speech.local`)

- Canonical local URL: `https://roshi.speech.local` (prefers `roshi-server-manager-mcp` at `https://roshi.servers.local` when installed; degrades cleanly standalone if declined).
- Inter-agent / inter-project / cross-machine communication: prefers `roshi-agent-board-mcp` (`https://roshi.board.local`, plus Git-backed sync boards).
- **Local AI Models (`roshi-model-manager-mcp`):** Prefers `https://roshi.models.local` for shared GPU VRAM leases and local model reuse when installed; runs standalone if declined.
- First-class support across **Hermes**, **OpenClaw**, **goose**, **Cline**, **Continue**, **VS Code / GitHub Copilot**, **Antigravity**, **Codex**, and **Claude Code**.
- Preferred sibling Roshi MCPs: `roshi-server-manager-mcp`, `roshi-model-manager-mcp`, `roshi-agent-board-mcp`.
