"""Roshi's Speech MCP — Antigravity / MCP 2.x Server for 100% Local Speech Output, Audio Generation & Triggers.

Capabilities:
- Multi-tier local speech engines:
  - instant: OS-native SAPI / say / espeak-ng (zero downloads, safety fallback)
  - fast: Kokoro-82M via kokoro-onnx (ultra-low latency, 50+ voices, voice blending)
  - quality / design / clone: Qwen3-TTS 0.6B/1.7B on local GPU (expressive style instructions,
    natural-language Voice Design, 3-second zero-shot voice cloning, auto-VRAM idle unloading)
- Procedural earcon chimes (attention, question, done, success, error, alert, warning, ping)
- Serialized priority playback queue preventing overlapping speech across concurrent agents/triggers
- Local Trigger Daemon (https://roshi.speech.local + OpenAI /v1/audio/speech + drop-folder inbox watcher)
- Antigravity lifecycle hooks + copy-pasteable trigger snippets for Recorder MCP, Signal MCP, and scripts
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations

from .audio_out import list_audio_output_devices
from .chimes import list_chimes
from .config import ConfigStore, VoiceProfile, get_inbox_dir, get_output_dir
from .daemon import (
    daemon_health,
    start_daemon_background,
    stop_daemon,
    try_dispatch_to_daemon,
)
from .desktop_app import open_dashboard_window
from .engines import SpeechService
from .hooks import (
    ALL_HOOK_EVENTS,
    get_external_trigger_snippets,
    write_plugin_hooks_file,
)
from .hosting import default_state_dir as hosting_state_dir, handle_hosting_action
from .runtime import (
    MissingDependenciesError,
    ensure_dependencies,
    inspect_runtime,
)

config_store = ConfigStore()
service = SpeechService(config_store=config_store)

mcp = MCPServer(
    name="roshi-speech-mcp",
    instructions=(
        "100% local speech synthesis, spoken attention notifications, audio generation, and trigger daemon. "
        "Supports fast everyday speech via Kokoro-82M (profile='fast'), native CUDA C++ multilingual "
        "NVIDIA Magpie TTS 357M via NeMo-Speech.cpp (profile='magpie', voices Aria/Jason/John/Leo/Sofia), "
        "expressive GPU neural speech, Voice Design, and 3-second voice cloning via Qwen3-TTS "
        "(profile='quality'|'design'|'clone'), plus zero-download OS speech (profile='instant') and procedural chimes. "
        "Use notify() when alerting the user that a task finished, errored, or needs their attention, speak() to read a "
        "short message aloud, and generate_audio() to export WAV/MP3/OGG/FLAC files. If any tool returns "
        "status='missing_dependencies', tell the user and offer to run setup_dependencies(...)."
    ),
)


# ----------------------------------------------------------------------
# Runtime Doctor & Setup
# ----------------------------------------------------------------------


@mcp.tool(
    title="Speech Runtime Doctor",
    description=(
        "Inspect local GPU hardware, audio playback devices, installed TTS engines "
        "(instant OS speech, fast Kokoro-82M ONNX, native CUDA C++ NVIDIA Magpie 357M, high-quality Qwen3-TTS GPU), "
        "cached models, FFmpeg, quiet-hours/mute status, running trigger daemon, and hook configuration."
    ),
    annotations=ToolAnnotations(
        title="Speech Runtime Doctor",
        read_only_hint=True,
        destructive_hint=False,
        idempotent_hint=True,
        open_world_hint=False,
    ),
)
def speech_doctor(profile: str = "fast") -> dict[str, Any]:
    """Return full local speech runtime, audio device, daemon, and model readiness report."""
    report = inspect_runtime(profile=profile)
    settings = config_store.load_settings()
    report["settings_summary"] = {
        "default_profile": settings.default_profile,
        "default_voice": settings.default_voice,
        "default_quality_voice": settings.default_quality_voice,
        "default_quality_model": settings.default_quality_model,
        "muted": settings.muted,
        "quiet_hours": settings.quiet_hours,
        "in_quiet_hours_now": config_store.is_quiet_hours(settings),
        "hook_enabled": settings.hook_enabled,
        "hook_events": settings.hook_events,
    }
    report["daemon"] = daemon_health(config_store) or {"status": "stopped"}
    report["output_dir"] = str(get_output_dir())
    report["inbox_dir"] = str(get_inbox_dir())
    report["chimes"] = list_chimes()
    return report


@mcp.tool(
    title="Setup & Install Speech Dependencies",
    description=(
        "Automatically download and configure local TTS engines without admin rights: "
        "profile='fast' downloads Kokoro-82M ONNX + 50-voice pack (~350 MB); "
        "profile='magpie' installs NVIDIA NeMo-Speech.cpp and pulls Magpie TTS 357M + NanoCodec; "
        "profile='quality' creates an isolated CUDA GPU venv with PyTorch + Qwen3-TTS; "
        "profile='all' sets up all three."
    ),
    annotations=ToolAnnotations(
        title="Setup & Install Speech Dependencies",
        read_only_hint=False,
        destructive_hint=False,
        idempotent_hint=True,
        open_world_hint=True,
    ),
)
def setup_dependencies(
    profile: str = "fast",
    kokoro_variant: str = "fp32",
    install_gpu_torch: bool = True,
    force_reinstall_torch: bool = False,
    preload_qwen_model: str | None = None,
) -> dict[str, Any]:
    """Install missing fast (Kokoro-82M) and/or high-quality GPU (Qwen3-TTS) runtimes and models.

    Args:
        profile: 'fast', 'quality', 'design', 'clone', or 'all'.
        kokoro_variant: 'fp32' (default, best quality), 'fp16', or 'int8' (smallest/fastest CPU).
        install_gpu_torch: Install CUDA-enabled PyTorch (cu128) when an NVIDIA GPU is detected.
        force_reinstall_torch: Force reinstall PyTorch in the isolated quality venv.
        preload_qwen_model: Optional Qwen3 model alias to pre-download ('1.7b-custom', '0.6b-custom', '1.7b-design', '1.7b-base').
    """
    return ensure_dependencies(
        profile=profile,
        kokoro_variant=kokoro_variant,
        install_gpu_torch=install_gpu_torch,
        force_reinstall_torch=force_reinstall_torch,
        preload_qwen_model=preload_qwen_model,
    )


# ----------------------------------------------------------------------
# Speaking, Attention Notifications & Audio Generation
# ----------------------------------------------------------------------


@mcp.tool(
    title="Speak Aloud Locally",
    description=(
        "Synthesize speech 100% locally and play it through the local audio output queue. "
        "Supports fast Kokoro-82M (profile='fast', default), expressive GPU Qwen3-TTS "
        "(profile='quality'|'design'|'clone'), instant OS speech (profile='instant'), "
        "named voice_profiles ('kit', 'kit-hq', 'attention', 'alert', 'narrator'), "
        "voice blending ('af_heart:0.6+am_michael:0.4'), optional earcon chime, priority, and interrupt."
    ),
    annotations=ToolAnnotations(
        title="Speak Aloud Locally",
        read_only_hint=False,
        destructive_hint=False,
        idempotent_hint=False,
        open_world_hint=False,
    ),
)
def speak(
    text: str,
    profile: str | None = None,
    voice_profile: str | None = None,
    voice: str | None = None,
    speed: float | None = None,
    language: str | None = None,
    instruct: str | None = None,
    voice_description: str | None = None,
    ref_audio: str | None = None,
    ref_text: str | None = None,
    chime: str | None = None,
    priority: str = "normal",
    interrupt: bool = False,
    wait: bool = False,
    device: str | int | None = None,
    volume: float | None = None,
    save_path: str | None = None,
    audio_format: str | None = None,
    clean_markdown: bool | None = None,
    allow_fallback: bool | None = None,
) -> dict[str, Any]:
    """Speak text aloud locally (auto-routes through the warm trigger daemon if running)."""
    payload = {
        "text": text,
        "profile": profile,
        "voice_profile": voice_profile,
        "voice": voice,
        "speed": speed,
        "language": language,
        "instruct": instruct,
        "voice_description": voice_description,
        "ref_audio": ref_audio,
        "ref_text": ref_text,
        "chime": chime,
        "priority": priority,
        "interrupt": interrupt,
        "wait": wait,
        "device": device,
        "volume": volume,
        "save_path": save_path,
        "audio_format": audio_format,
        "clean_markdown": clean_markdown,
        "allow_fallback": allow_fallback,
    }
    via_daemon = try_dispatch_to_daemon("/speak", payload, config=config_store, timeout=120.0 if wait else 30.0)
    if via_daemon is not None:
        return via_daemon

    try:
        return service.speak(
            text=text,
            profile=profile,
            voice_profile=voice_profile,
            voice=voice,
            speed=speed,
            language=language,
            instruct=instruct,
            voice_description=voice_description,
            ref_audio=ref_audio,
            ref_text=ref_text,
            chime=chime,
            priority=priority,
            interrupt=interrupt,
            wait=wait,
            device=device,
            volume=volume,
            save_path=save_path,
            audio_format=audio_format,
            clean_markdown=clean_markdown,
            allow_fallback=allow_fallback,
        )
    except MissingDependenciesError as exc:
        return exc.payload


@mcp.tool(
    title="Spoken System / Attention Notification",
    description=(
        "Alert the user locally with an event-appropriate chime and concise spoken message when "
        "something finishes, errors, or needs their attention. Respects quiet hours, mute state, "
        "priority, and cooldown deduplication."
    ),
    annotations=ToolAnnotations(
        title="Spoken System / Attention Notification",
        read_only_hint=False,
        destructive_hint=False,
        idempotent_hint=False,
        open_world_hint=False,
    ),
)
def notify(
    event_type: str = "attention",
    message: str = "",
    title: str = "",
    profile: str | None = None,
    voice_profile: str | None = None,
    voice: str | None = None,
    chime: str | None = None,
    priority: str | None = None,
    interrupt: bool = False,
    wait: bool = False,
    device: str | int | None = None,
    volume: float | None = None,
    chime_only: bool = False,
) -> dict[str, Any]:
    """Speak a structured attention/status notification (event_type: attention|question|done|success|error|alert|warning|progress|reminder)."""
    payload = {
        "event_type": event_type,
        "message": message,
        "title": title,
        "profile": profile,
        "voice_profile": voice_profile,
        "voice": voice,
        "chime": chime,
        "priority": priority,
        "interrupt": interrupt,
        "wait": wait,
        "device": device,
        "volume": volume,
        "chime_only": chime_only,
    }
    via_daemon = try_dispatch_to_daemon("/notify", payload, config=config_store, timeout=60.0 if wait else 20.0)
    if via_daemon is not None:
        return via_daemon

    try:
        return service.notify(
            event_type=event_type,
            message=message,
            title=title,
            profile=profile,
            voice_profile=voice_profile,
            voice=voice,
            chime=chime,
            priority=priority,
            interrupt=interrupt,
            wait=wait,
            device=device,
            volume=volume,
            chime_only=chime_only,
        )
    except MissingDependenciesError as exc:
        return exc.payload


@mcp.tool(
    title="Generate Local Speech Audio File",
    description=(
        "Generate high-quality or fast local speech audio saved to disk (WAV, MP3, OGG, FLAC, M4A) "
        "under ~/RoshiSpeech/generated/ or a custom path. Supports Kokoro-82M (fast), Qwen3-TTS "
        "CustomVoice with style instructions (quality), Qwen3-TTS Voice Design (design), and "
        "3-second zero-shot voice cloning (clone). Optionally plays the generated file immediately."
    ),
    annotations=ToolAnnotations(
        title="Generate Local Speech Audio File",
        read_only_hint=False,
        destructive_hint=False,
        idempotent_hint=False,
        open_world_hint=False,
    ),
)
def generate_audio(
    text: str,
    output_path: str | None = None,
    audio_format: str = "wav",
    profile: str | None = None,
    voice_profile: str | None = None,
    voice: str | None = None,
    speed: float | None = None,
    language: str | None = None,
    instruct: str | None = None,
    voice_description: str | None = None,
    ref_audio: str | None = None,
    ref_text: str | None = None,
    quality_model: str | None = None,
    chime: str | None = None,
    clean_markdown: bool = False,
    play: bool = False,
    wait: bool = False,
    allow_fallback: bool = False,
) -> dict[str, Any]:
    """Generate a local speech audio file with either fast (Kokoro) or high-quality (Qwen3-TTS) synthesis."""
    try:
        return service.generate_audio_file(
            text=text,
            output_path=output_path,
            audio_format=audio_format,
            profile=profile,
            voice_profile=voice_profile,
            voice=voice,
            speed=speed,
            language=language,
            instruct=instruct,
            voice_description=voice_description,
            ref_audio=ref_audio,
            ref_text=ref_text,
            quality_model=quality_model,
            chime=chime,
            clean_markdown=clean_markdown,
            play=play,
            wait=wait,
            allow_fallback=allow_fallback,
        )
    except MissingDependenciesError as exc:
        return exc.payload


@mcp.tool(
    title="Play Local Audio File or Chime",
    description=(
        "Play any local audio file (WAV, MP3, OGG, FLAC, M4A) or built-in notification chime "
        "(attention, question, done, success, error, alert, warning, ping, progress) through local speakers."
    ),
    annotations=ToolAnnotations(
        title="Play Local Audio File or Chime",
        read_only_hint=False,
        destructive_hint=False,
        idempotent_hint=False,
        open_world_hint=False,
    ),
)
def play_audio(
    audio_path: str | None = None,
    chime: str | None = None,
    device: str | int | None = None,
    volume: float | None = None,
    priority: str = "normal",
    interrupt: bool = False,
    wait: bool = False,
) -> dict[str, Any]:
    """Play a local audio file and/or procedural chime."""
    endpoint = "/chime" if (chime and not audio_path) else "/play"
    payload = {
        "audio_path": audio_path,
        "chime": chime,
        "device": device,
        "volume": volume,
        "priority": priority,
        "interrupt": interrupt,
        "wait": wait,
    }
    via_daemon = try_dispatch_to_daemon(endpoint, payload, config=config_store, timeout=60.0 if wait else 10.0)
    if via_daemon is not None:
        return via_daemon
    return service.play_audio_or_chime(
        audio_path=audio_path,
        chime=chime,
        device=device,
        volume=volume,
        priority=priority,
        interrupt=interrupt,
        wait=wait,
    )


@mcp.tool(
    title="Stop Speaking / Clear Queue",
    description="Immediately stop active speech playback, optionally clear queued announcements, and optionally unload the GPU Qwen3-TTS worker to free VRAM.",
    annotations=ToolAnnotations(
        title="Stop Speaking / Clear Queue",
        read_only_hint=False,
        destructive_hint=False,
        idempotent_hint=True,
        open_world_hint=False,
    ),
)
def stop_speaking(clear_queue: bool = True, unload_gpu: bool = False) -> dict[str, Any]:
    """Stop active playback immediately and optionally free GPU VRAM."""
    daemon_res = try_dispatch_to_daemon("/stop", {"clear_queue": clear_queue}, config=config_store, timeout=3.0)
    local_res = service.player.stop(clear_queue=clear_queue)
    gpu_res = None
    if unload_gpu:
        try_dispatch_to_daemon("/unload", {}, config=config_store, timeout=5.0)
        gpu_res = service.qwen_engine.unload()
    return {"local": local_res, "daemon": daemon_res, "gpu_unload": gpu_res}


# ----------------------------------------------------------------------
# Voices, Profiles, Devices & Settings
# ----------------------------------------------------------------------


@mcp.tool(
    title="List Available Voices & Chimes",
    description="List all built-in Kokoro-82M voices (50+), Qwen3-TTS studio speakers, OS native voices, saved named voice profiles, and procedural chimes.",
    annotations=ToolAnnotations(
        title="List Available Voices & Chimes",
        read_only_hint=True,
        destructive_hint=False,
        idempotent_hint=True,
        open_world_hint=False,
    ),
)
def list_voices(engine: str = "all") -> dict[str, Any]:
    """List voices across Kokoro, Qwen3-TTS, OS system speech, plus saved profiles and chimes."""
    data = service.list_voices(engine=engine)
    data["chimes"] = list_chimes()
    return data


@mcp.tool(
    title="Manage Saved Voice Profiles",
    description=(
        "List, save, or delete reusable named voice profiles (for example 'kit', 'briefing', "
        "or a custom cloned voice with ref_audio + ref_text, or a Voice Design description)."
    ),
    annotations=ToolAnnotations(
        title="Manage Saved Voice Profiles",
        read_only_hint=False,
        destructive_hint=False,
        idempotent_hint=True,
        open_world_hint=False,
    ),
)
def manage_voice_profiles(
    action: str = "list",
    name: str | None = None,
    engine: str = "kokoro",
    profile: str = "fast",
    voice: str = "af_heart",
    speed: float = 1.0,
    language: str = "en-us",
    instruct: str = "",
    voice_description: str = "",
    ref_audio: str = "",
    ref_text: str = "",
    chime: str = "",
    notes: str = "",
) -> dict[str, Any]:
    """Manage reusable voice profiles (action: 'list' | 'save' | 'delete')."""
    act = (action or "list").strip().lower()
    if act == "list":
        return {"profiles": config_store.list_profiles()}
    if not name:
        return {"status": "error", "error": "name is required for save/delete."}
    if act == "save":
        vp = VoiceProfile(
            name=name.strip(),
            engine=engine,
            profile=profile,
            voice=voice,
            speed=speed,
            language=language,
            instruct=instruct,
            voice_description=voice_description,
            ref_audio=ref_audio,
            ref_text=ref_text,
            chime=chime,
            notes=notes,
        )
        config_store.save_profile(vp)
        return {"status": "saved", "profile": vp.to_dict()}
    if act == "delete":
        ok = config_store.delete_profile(name.strip())
        return {"status": "deleted" if ok else "not_found", "name": name.strip()}
    return {"status": "error", "error": f"Unknown action: {action}"}


@mcp.tool(
    title="List Local Audio Output Devices",
    description="List all local speakers, headphones, Bluetooth audio outputs, and virtual audio devices available for playback.",
    annotations=ToolAnnotations(
        title="List Local Audio Output Devices",
        read_only_hint=True,
        destructive_hint=False,
        idempotent_hint=True,
        open_world_hint=False,
    ),
)
def list_audio_devices() -> dict[str, Any]:
    """Return local audio playback devices and active default output."""
    return list_audio_output_devices()


@mcp.tool(
    title="Manage Speech Settings, Mute & Quiet Hours",
    description=(
        "Get or update persistent speech settings: default_profile ('fast'|'quality'|'instant'), "
        "default_voice, default_quality_voice, default_speed, default_device, volume (0.0-1.5), "
        "muted/unmuted, quiet_hours (e.g. '23:00-07:00'), cooldown_seconds, and clean_markdown."
    ),
    annotations=ToolAnnotations(
        title="Manage Speech Settings, Mute & Quiet Hours",
        read_only_hint=False,
        destructive_hint=False,
        idempotent_hint=True,
        open_world_hint=False,
    ),
)
def manage_settings(
    action: str = "get",
    default_profile: str | None = None,
    default_voice: str | None = None,
    default_quality_voice: str | None = None,
    default_quality_model: str | None = None,
    default_speed: float | None = None,
    default_device: str | int | None = None,
    volume: float | None = None,
    quiet_hours: str | None = None,
    quiet_hours_allow_urgent: bool | None = None,
    cooldown_seconds: float | None = None,
    max_spoken_chars: int | None = None,
    clean_markdown: bool | None = None,
    allow_fallback: bool | None = None,
) -> dict[str, Any]:
    """Get or update persistent speech preferences (action: 'get' | 'set' | 'mute' | 'unmute')."""
    act = (action or "get").strip().lower()
    if act == "mute":
        s = config_store.update_settings(muted=True)
        return {"status": "muted", "settings": s.to_dict()}
    if act == "unmute":
        s = config_store.update_settings(muted=False)
        return {"status": "unmuted", "settings": s.to_dict()}
    if act == "set":
        s = config_store.update_settings(
            default_profile=default_profile,
            default_voice=default_voice,
            default_quality_voice=default_quality_voice,
            default_quality_model=default_quality_model,
            default_speed=default_speed,
            default_device=default_device,
            volume=volume,
            quiet_hours=quiet_hours,
            quiet_hours_allow_urgent=quiet_hours_allow_urgent,
            cooldown_seconds=cooldown_seconds,
            max_spoken_chars=max_spoken_chars,
            clean_markdown=clean_markdown,
            allow_fallback=allow_fallback,
        )
        return {"status": "updated", "settings": s.to_dict()}
    s = config_store.load_settings()
    out = s.to_dict()
    out["in_quiet_hours_now"] = config_store.is_quiet_hours(s)
    return {"status": "ok", "settings": out}


# ----------------------------------------------------------------------
# External Triggers: Local Daemon & Antigravity Hooks
# ----------------------------------------------------------------------


@mcp.tool(
    title="Manage Local-Only / Intranet (LAN) Hosting",
    description=(
        "Inspect or toggle Local-Only vs Intranet (LAN) hosting for Roshi's Speech MCP "
        "(https://roshi.speech.local/). Defaults strictly to local_only; enabling intranet "
        "auto-generates a Bearer token and syncs exposure policy to Roshi's Server Manager. "
        "Never returns raw tokens."
    ),
    annotations=ToolAnnotations(
        title="Manage Local-Only / Intranet (LAN) Hosting",
        read_only_hint=False,
        destructive_hint=False,
        idempotent_hint=True,
        open_world_hint=False,
    ),
)
def manage_hosting(action: str = "status", require_auth: bool = True) -> dict[str, Any]:
    """Manage Local-Only / Intranet (LAN) hosting (action: 'status' | 'enable_intranet' | 'disable_intranet' | 'rotate_token')."""
    s = ConfigStore(config_dir=hosting_state_dir()).load_settings()
    return handle_hosting_action(
        action=action,
        require_auth=require_auth,
        state_dir=hosting_state_dir(),
        port=s.daemon_port,
    )


@mcp.tool(
    title="Open Speech Dashboard Desktop App",
    description=(
        "Ensure the local Speech Trigger Daemon is running and open Roshi's Speech dashboard "
        "(https://roshi.speech.local/) as a native chromeless desktop app window. Prefers an "
        "already-installed local PWA or Roshi Local Desktop App shortcut first; otherwise launches "
        "Edge/Chrome/Brave in chromeless --app mode (1120x840 centered)."
    ),
    annotations=ToolAnnotations(
        title="Open Speech Dashboard Desktop App",
        read_only_hint=False,
        destructive_hint=False,
        idempotent_hint=True,
        open_world_hint=False,
    ),
)
def open_dashboard(prefer_installed_app: bool = True) -> dict[str, Any]:
    """Ensure the Speech Trigger Daemon is running and open the dashboard as a native desktop app window."""
    s = ConfigStore(config_dir=hosting_state_dir()).load_settings()
    return open_dashboard_window(
        port=s.daemon_port,
        state_dir=hosting_state_dir(),
        prefer_installed_app=prefer_installed_app,
    )


@mcp.tool(
    title="Manage Local Speech Trigger Daemon",
    description=(
        "Start, stop, or inspect the persistent local Speech Trigger Daemon (https://roshi.speech.local "
        "+ OpenAI-compatible /v1/audio/speech + ~/RoshiSpeech/inbox/ drop-folder watcher). "
        "Keeps models warm in memory and serializes audio from Antigravity, hooks, Recorder MCP, "
        "Signal MCP, PowerShell scripts, and external apps into one clean non-overlapping speaker queue."
    ),
    annotations=ToolAnnotations(
        title="Manage Local Speech Trigger Daemon",
        read_only_hint=False,
        destructive_hint=False,
        idempotent_hint=True,
        open_world_hint=False,
    ),
)
def manage_trigger_daemon(
    action: str = "status",
    host: str | None = None,
    port: int | None = None,
    watch_dir: str | None = None,
    require_auth: bool = False,
) -> dict[str, Any]:
    """Control the background local trigger daemon (action: 'status' | 'start' | 'stop' | 'snippets')."""
    act = (action or "status").strip().lower()
    if act == "start":
        res = start_daemon_background(
            host=host,
            port=port,
            watch_dir=watch_dir,
            require_auth=require_auth,
            config=config_store,
        )
        res["snippets"] = get_external_trigger_snippets(config_store)
        return res
    if act == "stop":
        return stop_daemon(config=config_store)
    if act == "snippets":
        return {"snippets": get_external_trigger_snippets(config_store)}
    health = daemon_health(config_store)
    return {
        "running": health is not None,
        "daemon": health,
        "snippets": get_external_trigger_snippets(config_store),
    }


@mcp.tool(
    title="Manage Antigravity Speech Hooks & External Triggers",
    description=(
        "Enable, disable, or customize automatic spoken attention hooks for Antigravity lifecycle events "
        "(ask_question, stop_done, stop_error, stop_limit, tool_error), and return ready-to-use trigger "
        "commands for Roshi's Recorder MCP, Roshi's Signal MCP, PowerShell, and OpenAI-compatible apps."
    ),
    annotations=ToolAnnotations(
        title="Manage Antigravity Speech Hooks & External Triggers",
        read_only_hint=False,
        destructive_hint=False,
        idempotent_hint=True,
        open_world_hint=False,
    ),
)
def manage_hooks(
    action: str = "status",
    events: list[str] | None = None,
    profile: str | None = None,
    voice: str | None = None,
    chime: bool | None = None,
) -> dict[str, Any]:
    """Configure automatic Antigravity spoken hooks (action: 'status' | 'enable' | 'disable' | 'configure')."""
    act = (action or "status").strip().lower()
    if act in ("enable", "install"):
        valid_events = [e for e in (events or []) if e in ALL_HOOK_EVENTS] or None
        s = config_store.update_settings(
            hook_enabled=True,
            hook_events=valid_events,
            hook_profile=profile,
            hook_voice=voice,
            hook_chime=chime,
        )
        plugin_dir = Path.home() / ".gemini" / "config" / "plugins" / "roshi-speech-mcp"
        hooks_path = None
        if plugin_dir.exists():
            hooks_path = str(write_plugin_hooks_file(plugin_dir, enabled=True))
        return {
            "status": "enabled",
            "hooks_json_path": hooks_path,
            "hook_events": s.hook_events,
            "hook_profile": s.hook_profile,
            "hook_voice": s.hook_voice or s.default_voice,
            "available_events": ALL_HOOK_EVENTS,
            "snippets": get_external_trigger_snippets(config_store),
        }
    if act == "disable":
        s = config_store.update_settings(hook_enabled=False)
        return {"status": "disabled", "hook_enabled": s.hook_enabled}
    if act == "configure":
        valid_events = [e for e in (events or []) if e in ALL_HOOK_EVENTS] or None
        s = config_store.update_settings(
            hook_events=valid_events,
            hook_profile=profile,
            hook_voice=voice,
            hook_chime=chime,
        )
        return {
            "status": "configured",
            "hook_enabled": s.hook_enabled,
            "hook_events": s.hook_events,
            "hook_profile": s.hook_profile,
            "hook_voice": s.hook_voice or s.default_voice,
            "available_events": ALL_HOOK_EVENTS,
        }

    s = config_store.load_settings()
    return {
        "hook_enabled": s.hook_enabled,
        "hook_events": s.hook_events,
        "hook_profile": s.hook_profile,
        "hook_voice": s.hook_voice or s.default_voice,
        "hook_chime": s.hook_chime,
        "available_events": ALL_HOOK_EVENTS,
        "snippets": get_external_trigger_snippets(config_store),
    }



# Roshi / TWiN ecosystem auto-registration (non-blocking; no-op if roshi-server-manager-mcp not installed)
def _register_roshi_ecosystem() -> None:
    try:
        from .roshi_ecosystem import register_async
        register_async(
            server_id='roshi-speech-mcp',
            name="Roshi's Speech MCP",
            blurb='100% local speech output, chimes, Kokoro-82M / Magpie / Qwen3-TTS, and HTTP trigger daemon.',
            local_hostname='roshi.speech.local',
            port=8765,
            category='media',
            avatar_preset='media-wave',
            health_url='https://roshi.speech.local/health',
        )
    except Exception:
        pass

def main() -> None:
    try:
        from .process_identity import apply_current_process_identity
        apply_current_process_identity("roshi-speech-mcp", "Roshi's Speech MCP")
    except Exception:
        pass
    _register_roshi_ecosystem()
    mcp.run()


if __name__ == "__main__":
    main()
