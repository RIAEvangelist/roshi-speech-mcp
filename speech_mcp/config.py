"""Persistent configuration, voice profiles, quiet hours, and cooldown management for Roshi's Speech MCP."""

from __future__ import annotations

import datetime as dt
import json
import os
import secrets
import threading
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

DEFAULT_CONFIG_DIR = Path.home() / ".roshi-speech-mcp"
DEFAULT_OUTPUT_DIR = Path.home() / "RoshiSpeech"
DEFAULT_CACHE_DIR = Path.home() / ".cache" / "roshi-speech-mcp"


def get_config_dir() -> Path:
    env = os.environ.get("ROSHI_SPEECH_CONFIG_DIR")
    return Path(env) if env else DEFAULT_CONFIG_DIR


def get_output_dir() -> Path:
    env = os.environ.get("ROSHI_SPEECH_OUTPUT_DIR")
    return Path(env) if env else DEFAULT_OUTPUT_DIR


def get_cache_dir() -> Path:
    env = os.environ.get("ROSHI_SPEECH_CACHE_DIR")
    return Path(env) if env else DEFAULT_CACHE_DIR


def get_inbox_dir() -> Path:
    return get_output_dir() / "inbox"


def _atomic_write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, path)
    if os.name != "nt":
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass


@dataclass
class SpeechSettings:
    default_profile: str = "fast"  # instant | fast | magpie | quality | design | clone
    default_voice: str = "af_heart"
    default_magpie_voice: str = "Aria"
    default_magpie_language: str = "en-US"
    default_quality_voice: str = "Ryan"
    default_quality_model: str = "1.7b"  # 0.6b | 1.7b
    default_speed: float = 1.05
    default_language: str = "en-us"
    default_device: str | int | None = None
    volume: float = 0.9
    muted: bool = False
    quiet_hours: str = ""  # e.g. "23:00-07:00"
    quiet_hours_allow_urgent: bool = True
    cooldown_seconds: float = 2.0
    max_spoken_chars: int = 1200
    clean_markdown: bool = True
    allow_fallback: bool = True
    idle_unload_seconds: int = 300
    daemon_host: str = "127.0.0.1"
    daemon_port: int = 8765
    daemon_token: str = ""
    hook_enabled: bool = False
    hook_events: list[str] = field(default_factory=lambda: ["ask_question", "stop_done", "stop_error"])
    hook_profile: str = "fast"
    hook_voice: str = ""
    hook_chime: bool = True
    hook_min_turn_seconds: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "SpeechSettings":
        valid = {k: v for k, v in raw.items() if k in cls.__dataclass_fields__}
        return cls(**valid)


@dataclass
class VoiceProfile:
    name: str
    engine: str = "kokoro"  # kokoro | qwen3 | system
    profile: str = "fast"  # instant | fast | quality | design | clone
    voice: str = "af_heart"
    speed: float = 1.0
    language: str = "en-us"
    instruct: str = ""
    voice_description: str = ""
    ref_audio: str = ""
    ref_text: str = ""
    chime: str = ""
    notes: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "VoiceProfile":
        valid = {k: v for k, v in raw.items() if k in cls.__dataclass_fields__}
        return cls(**valid)


BUILTIN_PROFILES: dict[str, VoiceProfile] = {
    "kit": VoiceProfile(
        name="kit",
        engine="kokoro",
        profile="fast",
        voice="af_heart",
        speed=1.08,
        language="en-us",
        chime="ping",
        notes="Warm, crisp everyday assistant voice for fast updates and notifications.",
    ),
    "kit-hq": VoiceProfile(
        name="kit-hq",
        engine="qwen3",
        profile="quality",
        voice="Ryan",
        speed=1.0,
        language="English",
        instruct="Speak warmly, clearly, and concisely like a calm, attentive assistant.",
        chime="ping",
        notes="High-quality Qwen3-TTS GPU assistant voice with warm conversational delivery.",
    ),
    "magpie-aria": VoiceProfile(
        name="magpie-aria",
        engine="magpie",
        profile="magpie",
        voice="Aria",
        speed=1.05,
        language="en-US",
        chime="ping",
        notes="NVIDIA Magpie 357M native CUDA C++ (NeMo-Speech.cpp) warm female voice.",
    ),
    "magpie-jason": VoiceProfile(
        name="magpie-jason",
        engine="magpie",
        profile="magpie",
        voice="Jason",
        speed=1.0,
        language="en-US",
        chime="",
        notes="NVIDIA Magpie 357M native CUDA C++ crisp male voice for briefings.",
    ),
    "attention": VoiceProfile(
        name="attention",
        engine="kokoro",
        profile="fast",
        voice="af_nova",
        speed=1.05,
        language="en-us",
        chime="attention",
        notes="Clear, friendly attention-getter when the system needs your input.",
    ),
    "alert": VoiceProfile(
        name="alert",
        engine="kokoro",
        profile="fast",
        voice="am_michael",
        speed=1.1,
        language="en-us",
        chime="alert",
        notes="Crisp, authoritative alert voice for errors and urgent system events.",
    ),
    "narrator": VoiceProfile(
        name="narrator",
        engine="kokoro",
        profile="fast",
        voice="bm_george",
        speed=0.98,
        language="en-gb",
        chime="",
        notes="Steady British narrator voice for longer summaries and briefings.",
    ),
    "narrator-hq": VoiceProfile(
        name="narrator-hq",
        engine="qwen3",
        profile="quality",
        voice="Aiden",
        speed=1.0,
        language="English",
        instruct="Speak with calm, studio-quality documentary narration pacing and clear diction.",
        chime="",
        notes="High-quality Qwen3-TTS GPU narration voice.",
    ),
}


class ConfigStore:
    """Thread-safe persistent settings, voice profiles, and notification cooldown state."""

    def __init__(self, config_dir: Path | str | None = None) -> None:
        self.config_dir = Path(config_dir) if config_dir else get_config_dir()
        self.config_path = self.config_dir / "config.json"
        self.profiles_path = self.config_dir / "voice_profiles.json"
        self.daemon_info_path = self.config_dir / "daemon.json"
        self._lock = threading.Lock()
        self._recent_messages: dict[str, float] = {}

    def load_settings(self) -> SpeechSettings:
        with self._lock:
            if not self.config_path.exists():
                settings = SpeechSettings(daemon_token=secrets.token_urlsafe(18))
                _atomic_write_json(self.config_path, settings.to_dict())
                return settings
            try:
                raw = json.loads(self.config_path.read_text(encoding="utf-8"))
                settings = SpeechSettings.from_dict(raw if isinstance(raw, dict) else {})
                if not settings.daemon_token:
                    settings.daemon_token = secrets.token_urlsafe(18)
                    _atomic_write_json(self.config_path, settings.to_dict())
                return settings
            except Exception:
                return SpeechSettings()

    def save_settings(self, settings: SpeechSettings) -> SpeechSettings:
        with self._lock:
            _atomic_write_json(self.config_path, settings.to_dict())
            return settings

    def update_settings(self, **updates: Any) -> SpeechSettings:
        settings = self.load_settings()
        for key, value in updates.items():
            if value is None:
                continue
            if hasattr(settings, key):
                setattr(settings, key, value)
        return self.save_settings(settings)

    def load_custom_profiles(self) -> dict[str, VoiceProfile]:
        with self._lock:
            if not self.profiles_path.exists():
                return {}
            try:
                raw = json.loads(self.profiles_path.read_text(encoding="utf-8"))
                if not isinstance(raw, dict):
                    return {}
                return {
                    k: VoiceProfile.from_dict({**v, "name": k})
                    for k, v in raw.items()
                    if isinstance(v, dict)
                }
            except Exception:
                return {}

    def list_profiles(self) -> dict[str, dict[str, Any]]:
        merged: dict[str, dict[str, Any]] = {}
        for name, prof in BUILTIN_PROFILES.items():
            d = prof.to_dict()
            d["builtin"] = True
            merged[name] = d
        for name, prof in self.load_custom_profiles().items():
            d = prof.to_dict()
            d["builtin"] = False
            merged[name] = d
        return merged

    def get_profile(self, name: str) -> VoiceProfile | None:
        custom = self.load_custom_profiles()
        if name in custom:
            return custom[name]
        return BUILTIN_PROFILES.get(name)

    def save_profile(self, profile: VoiceProfile) -> VoiceProfile:
        with self._lock:
            existing: dict[str, Any] = {}
            if self.profiles_path.exists():
                try:
                    existing = json.loads(self.profiles_path.read_text(encoding="utf-8"))
                except Exception:
                    existing = {}
            existing[profile.name] = profile.to_dict()
            _atomic_write_json(self.profiles_path, existing)
            return profile

    def delete_profile(self, name: str) -> bool:
        with self._lock:
            if not self.profiles_path.exists():
                return False
            try:
                existing = json.loads(self.profiles_path.read_text(encoding="utf-8"))
            except Exception:
                return False
            if name not in existing:
                return False
            del existing[name]
            _atomic_write_json(self.profiles_path, existing)
            return True

    def is_quiet_hours(self, settings: SpeechSettings | None = None, now: dt.datetime | None = None) -> bool:
        s = settings or self.load_settings()
        spec = (s.quiet_hours or "").strip()
        if not spec or "-" not in spec:
            return False
        try:
            start_s, end_s = [part.strip() for part in spec.split("-", 1)]
            sh, sm = [int(x) for x in start_s.split(":", 1)]
            eh, em = [int(x) for x in end_s.split(":", 1)]
            cur = now or dt.datetime.now()
            cur_min = cur.hour * 60 + cur.minute
            start_min = sh * 60 + sm
            end_min = eh * 60 + em
            if start_min <= end_min:
                return start_min <= cur_min < end_min
            return cur_min >= start_min or cur_min < end_min
        except Exception:
            return False

    def should_suppress(
        self,
        *,
        priority: str = "normal",
        dedupe_key: str = "",
        settings: SpeechSettings | None = None,
    ) -> tuple[bool, str]:
        s = settings or self.load_settings()
        if s.muted and priority != "urgent":
            return True, "muted"
        if self.is_quiet_hours(s):
            if not (priority == "urgent" and s.quiet_hours_allow_urgent):
                return True, f"quiet_hours ({s.quiet_hours})"
        if dedupe_key and s.cooldown_seconds > 0:
            now_t = time.monotonic()
            with self._lock:
                last = self._recent_messages.get(dedupe_key)
                if last is not None and (now_t - last) < s.cooldown_seconds:
                    return True, f"cooldown ({s.cooldown_seconds:.1f}s)"
                self._recent_messages[dedupe_key] = now_t
                # Prune old keys
                if len(self._recent_messages) > 256:
                    cutoff = now_t - max(60.0, s.cooldown_seconds * 4)
                    self._recent_messages = {
                        k: v for k, v in self._recent_messages.items() if v >= cutoff
                    }
        return False, ""
