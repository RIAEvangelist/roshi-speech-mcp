"""Standalone CLI for Roshi's Speech MCP — speak, notify, generate audio, run trigger daemon, and handle hooks."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from .audio_out import list_audio_output_devices
from .config import ConfigStore
from .daemon import (
    SpeechTriggerDaemon,
    daemon_health,
    start_daemon_background,
    stop_daemon,
    try_dispatch_to_daemon,
)
from .desktop_app import install_local_desktop_app, open_dashboard_window
from .engines import SpeechService
from .hooks import get_external_trigger_snippets, handle_hook_stdin
from .hosting import handle_hosting_action
from .runtime import ensure_dependencies, inspect_runtime


def _print_json(data: Any) -> None:
    print(json.dumps(data, indent=2, ensure_ascii=False))


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="roshi-speech-cli", description="Roshi's Speech MCP standalone CLI")
    sub = p.add_subparsers(dest="command", required=True)

    # doctor
    d = sub.add_parser("doctor", help="Inspect GPU, audio devices, installed models, and daemon")
    d.add_argument("--profile", default="fast", choices=["instant", "fast", "magpie", "quality", "design", "clone", "all"])

    # setup
    s = sub.add_parser("setup", help="Download and configure Kokoro (fast), Magpie (CUDA C++), and/or Qwen3-TTS (quality)")
    s.add_argument("--profile", default="fast", choices=["fast", "magpie", "quality", "design", "clone", "all"])
    s.add_argument("--kokoro-variant", default="fp32", choices=["fp32", "fp16", "int8"])
    s.add_argument("--cpu-only", action="store_true")
    s.add_argument("--preload-qwen", default=None, help="e.g. 1.7b-custom, 0.6b-custom, 1.7b-design, 1.7b-base")

    # speak
    sp = sub.add_parser("speak", help="Speak text aloud locally")
    sp.add_argument("text", help="Text to speak (or '-' to read from stdin)")
    sp.add_argument("--profile", default=None, choices=["instant", "fast", "magpie", "quality", "design", "clone"])
    sp.add_argument("--voice-profile", default=None)
    sp.add_argument("--voice", default=None)
    sp.add_argument("--speed", type=float, default=None)
    sp.add_argument("--language", default=None)
    sp.add_argument("--instruct", default=None)
    sp.add_argument("--voice-description", default=None)
    sp.add_argument("--ref-audio", default=None)
    sp.add_argument("--ref-text", default=None)
    sp.add_argument("--chime", default=None)
    sp.add_argument("--priority", default="normal", choices=["low", "normal", "high", "urgent"])
    sp.add_argument("--interrupt", action="store_true")
    sp.add_argument("--no-wait", action="store_true")
    sp.add_argument("--device", default=None)
    sp.add_argument("--volume", type=float, default=None)
    sp.add_argument("--save", default=None)
    sp.add_argument("--no-daemon", action="store_true")

    # notify
    nt = sub.add_parser("notify", help="Play an event chime and speak a short attention notification")
    nt.add_argument("event_type", help="attention|question|done|success|error|alert|warning|progress|reminder")
    nt.add_argument("message", nargs="?", default="")
    nt.add_argument("--title", default="")
    nt.add_argument("--profile", default=None)
    nt.add_argument("--voice", default=None)
    nt.add_argument("--chime", default=None)
    nt.add_argument("--priority", default=None)
    nt.add_argument("--interrupt", action="store_true")
    nt.add_argument("--chime-only", action="store_true")
    nt.add_argument("--no-wait", action="store_true")
    nt.add_argument("--no-daemon", action="store_true")

    # chime
    ch = sub.add_parser("chime", help="Play a built-in earcon chime")
    ch.add_argument("name", nargs="?", default="attention")
    ch.add_argument("--volume", type=float, default=None)
    ch.add_argument("--device", default=None)

    # generate
    gn = sub.add_parser("generate", help="Generate speech audio to a file (WAV/MP3/OGG/FLAC)")
    gn.add_argument("text", help="Text to synthesize (or '-' to read from stdin)")
    gn.add_argument("--out", "--output", dest="output_path", default=None)
    gn.add_argument("--format", dest="audio_format", default="wav")
    gn.add_argument("--profile", default=None, choices=["instant", "fast", "magpie", "quality", "design", "clone"])
    gn.add_argument("--voice-profile", default=None)
    gn.add_argument("--voice", default=None)
    gn.add_argument("--speed", type=float, default=None)
    gn.add_argument("--language", default=None)
    gn.add_argument("--instruct", default=None)
    gn.add_argument("--voice-description", default=None)
    gn.add_argument("--ref-audio", default=None)
    gn.add_argument("--ref-text", default=None)
    gn.add_argument("--quality-model", default=None, choices=["0.6b", "1.7b"])
    gn.add_argument("--chime", default=None)
    gn.add_argument("--play", action="store_true")

    # play
    pl = sub.add_parser("play", help="Play a local audio file")
    pl.add_argument("audio_path")
    pl.add_argument("--chime", default=None)
    pl.add_argument("--device", default=None)
    pl.add_argument("--volume", type=float, default=None)
    pl.add_argument("--interrupt", action="store_true")

    # stop
    sub.add_parser("stop", help="Stop active playback and clear queue")

    # voices / devices / snippets
    vc = sub.add_parser("voices", help="List available voices and profiles")
    vc.add_argument("--engine", default="all")
    sub.add_parser("devices", help="List local audio output devices")
    sub.add_parser("snippets", help="Show ready-to-use external trigger snippets")

    # daemon commands
    sv = sub.add_parser("serve", help="Run the warm local HTTP + OpenAI + drop-folder trigger daemon in foreground")
    sv.add_argument("--host", default="127.0.0.1")
    sv.add_argument("--port", type=int, default=8765)
    sv.add_argument("--watch-dir", default=None)
    sv.add_argument("--require-auth", action="store_true")

    ds = sub.add_parser("daemon-start", help="Start the local trigger daemon in the background")
    ds.add_argument("--host", default=None)
    ds.add_argument("--port", type=int, default=None)
    ds.add_argument("--watch-dir", default=None)
    ds.add_argument("--require-auth", action="store_true")

    sub.add_parser("daemon-status", help="Check local trigger daemon health")
    sub.add_parser("daemon-stop", help="Stop the local trigger daemon")

    # hosting commands
    hp = sub.add_parser("hosting", help="Manage Local-Only vs Intranet (LAN) hosting & Bearer auth")
    hsub = hp.add_subparsers(dest="hosting_action", required=True)
    hsub.add_parser("status", help="Show current Local-Only / Intranet (LAN) hosting status (secret-free)")
    hen = hsub.add_parser("enable-intranet", help="Enable opt-in Intranet (LAN) hosting with Bearer auth")
    hen.add_argument("--no-auth", dest="require_auth", action="store_false", default=True, help="Disable Bearer auth (not recommended)")
    hsub.add_parser("disable-intranet", help="Switch back to strict Local-Only (127.0.0.1) hosting")
    hsub.add_parser("rotate-token", help="Rotate the Intranet (LAN) Bearer authentication token")
    hopen = hsub.add_parser("open-dashboard", help="Open Roshi's Speech dashboard as a native desktop app window")
    hopen.add_argument(
        "--no-prefer-installed",
        dest="prefer_installed_app",
        action="store_false",
        default=True,
        help="Skip installed PWA/desktop shortcut lookup and launch a fresh chromeless browser window",
    )
    hinst = hsub.add_parser("install-app", help="Install Roshi's Speech as a Local Desktop App (Start Menu + Desktop shortcut)")
    hinst.add_argument(
        "--no-desktop-shortcut",
        dest="create_desktop_shortcut",
        action="store_false",
        default=True,
        help="Create Start Menu / Applications entry only without a Desktop shortcut",
    )

    # hook handler
    sub.add_parser("hook", help="Handle Antigravity lifecycle hook JSON on stdin (internal)")

    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    cfg = ConfigStore()

    if args.command == "hook":
        return handle_hook_stdin()

    if args.command == "doctor":
        data = inspect_runtime(profile=args.profile)
        data["daemon"] = daemon_health(cfg) or {"status": "stopped"}
        _print_json(data)
        return 0

    if args.command == "setup":
        _print_json(
            ensure_dependencies(
                profile=args.profile,
                kokoro_variant=args.kokoro_variant,
                install_gpu_torch=not args.cpu_only,
                preload_qwen_model=args.preload_qwen,
            )
        )
        return 0

    if args.command == "devices":
        _print_json(list_audio_output_devices())
        return 0

    if args.command == "snippets":
        _print_json(get_external_trigger_snippets(cfg))
        return 0

    if args.command == "serve":
        daemon = SpeechTriggerDaemon(
            host=args.host,
            port=args.port,
            watch_dir=Path(args.watch_dir) if args.watch_dir else None,
            require_auth=args.require_auth,
        )
        daemon.serve_forever()
        return 0

    if args.command == "daemon-start":
        _print_json(
            start_daemon_background(
                host=args.host,
                port=args.port,
                watch_dir=args.watch_dir,
                require_auth=args.require_auth,
                config=cfg,
            )
        )
        return 0

    if args.command == "daemon-status":
        _print_json({"running": daemon_health(cfg) is not None, "daemon": daemon_health(cfg)})
        return 0

    if args.command == "daemon-stop":
        _print_json(stop_daemon(cfg))
        return 0

    if args.command == "hosting":
        s = cfg.load_settings()
        if args.hosting_action == "open-dashboard":
            _print_json(
                open_dashboard_window(
                    port=s.daemon_port,
                    state_dir=cfg.config_dir,
                    prefer_installed_app=bool(getattr(args, "prefer_installed_app", True)),
                )
            )
            return 0
        if args.hosting_action == "install-app":
            _print_json(
                install_local_desktop_app(
                    port=s.daemon_port,
                    state_dir=cfg.config_dir,
                    create_desktop_shortcut=bool(getattr(args, "create_desktop_shortcut", True)),
                )
            )
            return 0
        _print_json(
            handle_hosting_action(
                action=args.hosting_action,
                require_auth=bool(getattr(args, "require_auth", True)),
                state_dir=cfg.config_dir,
                port=s.daemon_port,
            )
        )
        return 0

    if args.command == "stop":
        res = try_dispatch_to_daemon("/stop", {"clear_queue": True}, config=cfg, timeout=3.0)
        _print_json(res or {"status": "daemon_not_running"})
        return 0

    if args.command == "speak":
        text = sys.stdin.read() if args.text == "-" else args.text
        wait = not args.no_wait
        payload = {
            "text": text,
            "profile": args.profile,
            "voice_profile": args.voice_profile,
            "voice": args.voice,
            "speed": args.speed,
            "language": args.language,
            "instruct": args.instruct,
            "voice_description": args.voice_description,
            "ref_audio": args.ref_audio,
            "ref_text": args.ref_text,
            "chime": args.chime,
            "priority": args.priority,
            "interrupt": args.interrupt,
            "wait": wait,
            "device": args.device,
            "volume": args.volume,
            "save_path": args.save,
        }
        if not args.no_daemon:
            via = try_dispatch_to_daemon("/speak", payload, config=cfg, timeout=120.0 if wait else 30.0)
            if via is not None:
                _print_json(via)
                return 0
        svc = SpeechService(config_store=cfg)
        _print_json(svc.speak(**payload))
        return 0

    if args.command == "notify":
        wait = not args.no_wait
        payload = {
            "event_type": args.event_type,
            "message": args.message,
            "title": args.title,
            "profile": args.profile,
            "voice": args.voice,
            "chime": args.chime,
            "priority": args.priority,
            "interrupt": args.interrupt,
            "wait": wait,
            "chime_only": args.chime_only,
        }
        if not args.no_daemon:
            via = try_dispatch_to_daemon("/notify", payload, config=cfg, timeout=60.0 if wait else 20.0)
            if via is not None:
                _print_json(via)
                return 0
        svc = SpeechService(config_store=cfg)
        _print_json(svc.notify(**payload))
        return 0

    if args.command == "chime":
        payload = {"chime": args.name, "volume": args.volume, "device": args.device, "wait": True}
        via = try_dispatch_to_daemon("/chime", payload, config=cfg, timeout=10.0)
        if via is not None:
            _print_json(via)
            return 0
        svc = SpeechService(config_store=cfg)
        _print_json(svc.play_audio_or_chime(chime=args.name, volume=args.volume, device=args.device, wait=True))
        return 0

    if args.command == "generate":
        text = sys.stdin.read() if args.text == "-" else args.text
        svc = SpeechService(config_store=cfg)
        _print_json(
            svc.generate_audio_file(
                text=text,
                output_path=args.output_path,
                audio_format=args.audio_format,
                profile=args.profile,
                voice_profile=args.voice_profile,
                voice=args.voice,
                speed=args.speed,
                language=args.language,
                instruct=args.instruct,
                voice_description=args.voice_description,
                ref_audio=args.ref_audio,
                ref_text=args.ref_text,
                quality_model=args.quality_model,
                chime=args.chime,
                play=args.play,
                wait=args.play,
            )
        )
        return 0

    if args.command == "play":
        svc = SpeechService(config_store=cfg)
        _print_json(
            svc.play_audio_or_chime(
                audio_path=args.audio_path,
                chime=args.chime,
                device=args.device,
                volume=args.volume,
                interrupt=args.interrupt,
                wait=True,
            )
        )
        return 0

    if args.command == "voices":
        svc = SpeechService(config_store=cfg)
        _print_json(svc.list_voices(engine=args.engine))
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
