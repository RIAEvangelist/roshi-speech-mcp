"""Unified local TTS engine layer: Instant (OS), Fast (Kokoro-82M ONNX), and Quality/Design/Clone (Qwen3-TTS GPU)."""

from __future__ import annotations

import gc
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from .audio_out import (
    AudioPlaybackQueue,
    find_ffmpeg_bin,
    load_audio_file,
    prepend_chime,
    resample_linear,
    save_audio_file,
    write_wav_file,
)
from .chimes import EVENT_DEFAULT_CHIME, list_chimes, synthesize_chime
from .config import ConfigStore, SpeechSettings, VoiceProfile, _atomic_write_json, get_output_dir
from .roshi_ecosystem import (
    MODEL_MANAGER_URL,
    SPEECH_DAEMON_URL,
    get_model_manager_status,
    register_external_tts_model,
    request_model_manager_reclaim,
)
from .runtime import (
    QWEN_MODELS,
    QWEN_MODEL_CATALOG,
    MissingDependenciesError,
    detect_transcription_mcp,
    find_magpie_model_paths,
    find_nemo_speech_bin,
    get_kokoro_models_dir,
    get_quality_python,
    inspect_runtime,
)

# Built-in Kokoro v1.0 voice catalog (prefix maps cleanly to language)
KOKORO_VOICES: dict[str, list[str]] = {
    "en-us": [
        "af_heart", "af_alloy", "af_aoede", "af_bella", "af_jessica", "af_kore",
        "af_nicole", "af_nova", "af_river", "af_sarah", "af_sky",
        "am_adam", "am_echo", "am_eric", "am_fenrir", "am_liam", "am_michael",
        "am_onyx", "am_puck", "am_santa",
    ],
    "en-gb": [
        "bf_alice", "bf_emma", "bf_isabella", "bf_lily",
        "bm_daniel", "bm_fable", "bm_george", "bm_lewis",
    ],
    "es": ["ef_dora", "em_alex", "em_santa"],
    "fr-fr": ["ff_siwis"],
    "hi": ["hf_alpha", "hf_beta", "hm_omega", "hm_psi"],
    "it": ["if_sara", "im_nicola"],
    "ja": ["jf_alpha", "jf_gongitsune", "jf_nezumi", "jf_tebukuro", "jm_kumo"],
    "pt-br": ["pf_dora", "pm_alex", "pm_santa"],
    "cmn": ["zf_xiaobei", "zf_xiaoni", "zf_xiaoxiao", "zf_xiaoyi", "zm_yunjian", "zm_yunxi", "zm_yunxia", "zm_yunyang"],
}

KOKORO_PREFIX_LANG = {
    "a": "en-us",
    "b": "en-gb",
    "e": "es",
    "f": "fr-fr",
    "h": "hi",
    "i": "it",
    "j": "ja",
    "p": "pt-br",
    "z": "cmn",
}

QWEN_CUSTOM_SPEAKERS: list[dict[str, str]] = [
    {"name": "Ryan", "language": "English", "style": "Dynamic male voice with clear rhythmic drive"},
    {"name": "Aiden", "language": "English", "style": "Warm, articulate American male narrator voice"},
    {"name": "Vivian", "language": "Chinese / Multilingual", "style": "Bright, crisp young female voice"},
    {"name": "Serena", "language": "Chinese / Multilingual", "style": "Warm, gentle female voice"},
    {"name": "Uncle_Fu", "language": "Chinese / Multilingual", "style": "Seasoned, mellow low male voice"},
    {"name": "Dylan", "language": "Chinese (Beijing)", "style": "Natural conversational young male voice"},
    {"name": "Eric", "language": "Chinese (Sichuan)", "style": "Lively expressive male voice"},
    {"name": "Ono_Anna", "language": "Japanese / Multilingual", "style": "Playful, light Japanese female voice"},
    {"name": "Sohee", "language": "Korean / Multilingual", "style": "Warm, expressive Korean female voice"},
]

MAGPIE_VOICES: list[dict[str, str]] = [
    {"name": "Aria", "style": "Warm, crisp, natural female voice (default Magpie attention voice)"},
    {"name": "Jason", "style": "Clear, steady male voice for concise alerts and briefings"},
    {"name": "John", "style": "Grounded, calm lower male voice for narration"},
    {"name": "Leo", "style": "Energetic, expressive male voice"},
    {"name": "Sofia", "style": "Warm, articulate multilingual female voice"},
]

MAGPIE_LANG_MAP = {
    "en": "en-US",
    "en-us": "en-US",
    "english": "en-US",
    "en-gb": "en-US",
    "es": "es-ES",
    "spanish": "es-ES",
    "fr": "fr-FR",
    "fr-fr": "fr-FR",
    "french": "fr-FR",
    "de": "de-DE",
    "german": "de-DE",
    "it": "it-IT",
    "italian": "it-IT",
    "vi": "vi-VN",
    "vietnamese": "vi-VN",
    "zh": "zh-CN",
    "cmn": "zh-CN",
    "chinese": "zh-CN",
    "hi": "hi-IN",
    "hindi": "hi-IN",
    "ja": "ja-JP",
    "japanese": "ja-JP",
    "pt": "pt-BR",
    "pt-br": "pt-BR",
}

QWEN_LANG_MAP = {
    "en": "English",
    "en-us": "English",
    "en-gb": "English",
    "english": "English",
    "zh": "Chinese",
    "cmn": "Chinese",
    "chinese": "Chinese",
    "ja": "Japanese",
    "japanese": "Japanese",
    "ko": "Korean",
    "korean": "Korean",
    "de": "German",
    "german": "German",
    "fr": "French",
    "fr-fr": "French",
    "french": "French",
    "es": "Spanish",
    "spanish": "Spanish",
    "it": "Italian",
    "italian": "Italian",
    "pt": "Portuguese",
    "pt-br": "Portuguese",
    "portuguese": "Portuguese",
    "ru": "Russian",
    "russian": "Russian",
    "auto": "Auto",
}


def clean_for_speech(text: str, *, max_chars: int = 0) -> str:
    """Turn markdown/code-heavy agent messages into clean, natural spoken text."""
    s = (text or "").strip()
    if not s:
        return ""
    # Replace fenced code blocks cleanly
    s = re.sub(r"```[\s\S]*?```", " ", s)
    # Markdown links [label](url) -> label
    s = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", s)
    # Bare URLs -> domain or omitted
    s = re.sub(r"https?://\S+", "", s)
    # Inline code backticks
    s = re.sub(r"`([^`]+)`", r"\1", s)
    # Markdown headers / blockquotes / list bullets
    s = re.sub(r"(?m)^\s{0,3}(?:#{1,6}\s+|>\s*|[-*+]\s+)", "", s)
    # Bold/italic markers
    s = re.sub(r"(\*\*|__|\*|_)", "", s)
    # Collapse Windows/Unix file paths to their basename for natural speech
    s = re.sub(r"[A-Za-z]:\\(?:[^\\\s]+\\)+([^\\\s]+)", r"\1", s)
    # Normalize whitespace
    s = re.sub(r"\s+", " ", s).strip()
    if max_chars > 0 and len(s) > max_chars:
        cut = s[:max_chars]
        last_punct = max(cut.rfind("."), cut.rfind("!"), cut.rfind("?"))
        if last_punct > max_chars // 2:
            s = cut[: last_punct + 1]
        else:
            s = cut.rsplit(" ", 1)[0] + "..."
    return s


def chunk_text(text: str, max_chunk_chars: int = 340) -> list[str]:
    """Split long text on sentence boundaries to stay well inside TTS model sequence limits."""
    cleaned = re.sub(r"\s+", " ", (text or "").strip())
    if not cleaned:
        return []
    if len(cleaned) <= max_chunk_chars:
        return [cleaned]

    sentences = re.split(r"(?<=[.!?])\s+", cleaned)
    chunks: list[str] = []
    cur = ""
    for sent in sentences:
        if not sent:
            continue
        if len(cur) + len(sent) + 1 <= max_chunk_chars:
            cur = f"{cur} {sent}".strip()
        else:
            if cur:
                chunks.append(cur)
            if len(sent) <= max_chunk_chars:
                cur = sent
            else:
                # Hard-split extra-long sentence on commas or spaces
                words = sent.split(" ")
                cur = ""
                for w in words:
                    if len(cur) + len(w) + 1 <= max_chunk_chars:
                        cur = f"{cur} {w}".strip()
                    else:
                        if cur:
                            chunks.append(cur)
                        cur = w
    if cur:
        chunks.append(cur)
    return chunks


@dataclass
class SynthesisResult:
    samples: np.ndarray
    sample_rate: int
    engine: str
    profile: str
    voice: str
    model: str
    synthesis_seconds: float
    duration_seconds: float
    fallback_note: str = ""


class SystemEngine:
    """Zero-dependency instant OS speech engine (Windows SAPI / macOS say / Linux espeak-ng)."""

    def list_voices(self) -> list[str]:
        if sys.platform == "win32":
            ps = (
                "Add-Type -AssemblyName System.Speech; "
                "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
                "$s.GetInstalledVoices() | ForEach-Object { $_.VoiceInfo.Name }"
            )
            try:
                proc = subprocess.run(
                    ["powershell", "-NoProfile", "-Command", ps],
                    capture_output=True,
                    text=True,
                    timeout=8,
                )
                if proc.returncode == 0:
                    return [line.strip() for line in proc.stdout.splitlines() if line.strip()]
            except Exception:
                pass
        elif sys.platform == "darwin" and shutil.which("say"):
            try:
                proc = subprocess.run(["say", "-v", "?"], capture_output=True, text=True, timeout=8)
                if proc.returncode == 0:
                    return [line.split()[0] for line in proc.stdout.splitlines() if line.strip()]
            except Exception:
                pass
        return ["default"]

    def synthesize(self, text: str, *, voice: str = "", speed: float = 1.0) -> SynthesisResult:
        t0 = time.monotonic()
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
            tmp_wav = Path(tmp.name)
        try:
            if sys.platform == "win32":
                # Rate in SAPI is -10..10 (0 = 1.0x)
                rate = max(-10, min(10, int(round((speed - 1.0) * 6.0))))
                # Pass text via env var to avoid any PowerShell injection/escaping bugs
                env = dict(os.environ)
                env["ROSHI_SAPI_TEXT"] = text
                env["ROSHI_SAPI_OUT"] = str(tmp_wav)
                env["ROSHI_SAPI_VOICE"] = voice or ""
                env["ROSHI_SAPI_RATE"] = str(rate)
                ps = (
                    "Add-Type -AssemblyName System.Speech; "
                    "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
                    "$s.Rate = [int]$env:ROSHI_SAPI_RATE; "
                    "if ($env:ROSHI_SAPI_VOICE) { "
                    "  try { $s.SelectVoice($env:ROSHI_SAPI_VOICE) } catch { "
                    "    $m = $s.GetInstalledVoices() | Where-Object { $_.VoiceInfo.Name -like ('*' + $env:ROSHI_SAPI_VOICE + '*') } | Select-Object -First 1; "
                    "    if ($m) { $s.SelectVoice($m.VoiceInfo.Name) } "
                    "  } "
                    "}; "
                    "$s.SetOutputToWaveFile($env:ROSHI_SAPI_OUT); "
                    "$s.Speak($env:ROSHI_SAPI_TEXT); "
                    "$s.Dispose();"
                )
                subprocess.run(
                    ["powershell", "-NoProfile", "-Command", ps],
                    check=True,
                    env=env,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.PIPE,
                    timeout=60,
                )
            elif sys.platform == "darwin" and shutil.which("say"):
                rate_wpm = str(int(round(190 * max(0.5, min(2.0, speed)))))
                cmd = ["say", "-r", rate_wpm, "--data-format=LEI16@22050", "-o", str(tmp_wav)]
                if voice:
                    cmd.extend(["-v", voice])
                cmd.append(text)
                subprocess.run(cmd, check=True, timeout=60)
            else:
                espeak = shutil.which("espeak-ng") or shutil.which("espeak")
                if not espeak:
                    raise RuntimeError("No OS speech binary found (install espeak-ng or use profile='fast').")
                rate_wpm = str(int(round(175 * max(0.5, min(2.0, speed)))))
                cmd = [espeak, "-s", rate_wpm, "-w", str(tmp_wav)]
                if voice:
                    cmd.extend(["-v", voice])
                cmd.append(text)
                subprocess.run(cmd, check=True, timeout=60)

            samples, sr = load_audio_file(tmp_wav)
            if samples.ndim > 1:
                samples = samples.mean(axis=1)
        finally:
            try:
                tmp_wav.unlink(missing_ok=True)
            except OSError:
                pass

        elapsed = time.monotonic() - t0
        dur = float(samples.shape[0]) / float(sr) if sr > 0 else 0.0
        return SynthesisResult(
            samples=samples,
            sample_rate=sr,
            engine="system",
            profile="instant",
            voice=voice or "system-default",
            model="os-native",
            synthesis_seconds=round(elapsed, 3),
            duration_seconds=round(dur, 3),
        )


class KokoroEngine:
    """Fast, warm-in-memory Kokoro-82M ONNX neural speech engine with voice blending."""

    _VARIANT_FILES = {
        "fp32": "kokoro-v1.0.onnx",
        "fp16": "kokoro-v1.0.fp16.onnx",
        "int8": "kokoro-v1.0.int8.onnx",
    }

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._kokoro: Any = None
        self._model_path: Path | None = None
        self._voices_path: Path | None = None
        self._loaded_variant: str | None = None
        self._preferred_variant: str = "auto"

    def _variant_for_filename(self, fname: str) -> str:
        for vid, fn in self._VARIANT_FILES.items():
            if fn == fname:
                return vid
        return "fp32"

    def _locate_files(self, variant: str | None = None) -> tuple[Path, Path]:
        models_dir = get_kokoro_models_dir()
        voices_path = models_dir / "voices-v1.0.bin"
        req_var = (variant or self._preferred_variant or "auto").strip().lower()
        model_path = None
        if req_var in self._VARIANT_FILES:
            cand = models_dir / self._VARIANT_FILES[req_var]
            if cand.exists() and cand.stat().st_size > 50_000_000:
                model_path = cand
        else:
            for fname in ("kokoro-v1.0.onnx", "kokoro-v1.0.fp16.onnx", "kokoro-v1.0.int8.onnx"):
                cand = models_dir / fname
                if cand.exists() and cand.stat().st_size > 50_000_000:
                    model_path = cand
                    break
        if model_path is None or not voices_path.exists():
            env = inspect_runtime(profile="fast")
            raise MissingDependenciesError(
                {
                    "status": "missing_dependencies",
                    "profile": "fast",
                    "requested_variant": req_var,
                    "missing": env["missing_dependencies"],
                    "recommended_tool_call": "setup_dependencies(profile='fast')",
                    "agent_guidance": env["agent_guidance"] or "Call setup_dependencies(profile='fast') to download Kokoro-82M.",
                }
            )
        return model_path, voices_path

    def _ensure_loaded(self, variant: str | None = None) -> Any:
        with self._lock:
            req_var = (variant or self._preferred_variant or "auto").strip().lower()
            if self._kokoro is not None:
                if req_var == "auto" or req_var == self._loaded_variant:
                    return self._kokoro
                # Switch variant cleanly
                self._kokoro = None
                self._model_path = None
                self._loaded_variant = None
                gc.collect()
            try:
                from kokoro_onnx import Kokoro  # type: ignore
            except Exception as exc:
                env = inspect_runtime(profile="fast")
                raise MissingDependenciesError(
                    {
                        "status": "missing_dependencies",
                        "profile": "fast",
                        "missing": env["missing_dependencies"],
                        "recommended_tool_call": "setup_dependencies(profile='fast')",
                        "agent_guidance": f"kokoro-onnx not importable ({exc}). Call setup_dependencies(profile='fast').",
                    }
                ) from exc

            model_path, voices_path = self._locate_files(variant=req_var)
            self._kokoro = Kokoro(str(model_path), str(voices_path))
            self._model_path = model_path
            self._voices_path = voices_path
            self._loaded_variant = self._variant_for_filename(model_path.name)
            if req_var in self._VARIANT_FILES:
                self._preferred_variant = req_var
            return self._kokoro

    def warm_load(self, variant: str = "auto") -> dict[str, Any]:
        t0 = time.monotonic()
        req = (variant or "auto").strip().lower()
        if req in ("auto", "fp32", "fp16", "int8"):
            self._preferred_variant = req
        self._ensure_loaded(variant=req)
        st = self.status()
        st["load_seconds"] = round(time.monotonic() - t0, 3)
        return st

    def unload(self) -> dict[str, Any]:
        with self._lock:
            was_warm = self._kokoro is not None
            self._kokoro = None
            self._model_path = None
            self._voices_path = None
            self._loaded_variant = None
            gc.collect()
            return {"unloaded": True, "was_warm": was_warm}

    def status(self) -> dict[str, Any]:
        return {
            "warm": self._kokoro is not None,
            "model_file": self._model_path.name if self._model_path else None,
            "variant": self._loaded_variant,
            "preferred_variant": self._preferred_variant,
        }

    def _resolve_voice(self, kokoro: Any, voice: str) -> tuple[Any, str]:
        """Support single voice ('af_heart') or weighted blend ('af_heart:0.6+am_michael:0.4')."""
        spec = (voice or "af_heart").strip()
        if "+" not in spec:
            return spec, spec

        parts = [p.strip() for p in spec.split("+") if p.strip()]
        blended = None
        total_weight = 0.0
        first_name = "af_heart"
        for idx, part in enumerate(parts):
            if ":" in part:
                vname, w_str = part.split(":", 1)
                w = float(w_str)
            else:
                vname, w = part, 1.0
            vname = vname.strip()
            if idx == 0:
                first_name = vname
            style = kokoro.get_voice_style(vname)
            blended = style * w if blended is None else blended + (style * w)
            total_weight += w
        if blended is not None and total_weight > 0:
            blended = blended / total_weight
            return blended, first_name
        return "af_heart", "af_heart"

    def _infer_lang(self, voice_name: str, explicit_lang: str | None) -> str:
        if explicit_lang and explicit_lang.strip().lower() not in ("", "auto"):
            low = explicit_lang.strip().lower()
            aliases = {"en": "en-us", "english": "en-us", "uk": "en-gb", "british": "en-gb", "zh": "cmn", "fr": "fr-fr", "pt": "pt-br"}
            return aliases.get(low, low)
        if voice_name and len(voice_name) >= 2 and voice_name[1] in ("f", "m"):
            return KOKORO_PREFIX_LANG.get(voice_name[0].lower(), "en-us")
        return "en-us"

    def synthesize(
        self,
        text: str,
        *,
        voice: str = "af_heart",
        speed: float = 1.05,
        language: str | None = None,
        kokoro_variant: str | None = None,
    ) -> SynthesisResult:
        t0 = time.monotonic()
        kokoro = self._ensure_loaded(variant=kokoro_variant)
        voice_obj, base_name = self._resolve_voice(kokoro, voice)
        lang = self._infer_lang(base_name, language)
        chunks = chunk_text(text, max_chunk_chars=340)
        if not chunks:
            return SynthesisResult(
                samples=np.zeros(0, dtype=np.float32),
                sample_rate=24000,
                engine="kokoro",
                profile="fast",
                voice=voice,
                model=self._model_path.name if self._model_path else "kokoro-v1.0.onnx",
                synthesis_seconds=0.0,
                duration_seconds=0.0,
            )

        pieces: list[np.ndarray] = []
        sr = 24000
        pause = np.zeros(int(sr * 0.12), dtype=np.float32)
        for idx, chunk in enumerate(chunks):
            samples, sr = kokoro.create(chunk, voice=voice_obj, speed=float(speed), lang=lang)
            pieces.append(np.asarray(samples, dtype=np.float32))
            if idx < len(chunks) - 1:
                pieces.append(pause)

        full = np.concatenate(pieces) if len(pieces) > 1 else pieces[0]
        elapsed = time.monotonic() - t0
        dur = float(full.shape[0]) / float(sr) if sr > 0 else 0.0
        return SynthesisResult(
            samples=full,
            sample_rate=int(sr),
            engine="kokoro",
            profile="fast",
            voice=voice,
            model=self._model_path.name if self._model_path else "kokoro-v1.0.onnx",
            synthesis_seconds=round(elapsed, 3),
            duration_seconds=round(dur, 3),
        )


class MagpieEngine:
    """NVIDIA Magpie TTS 357M + NanoCodec native CUDA C++ engine via NeMo-Speech.cpp."""

    def _locate(self) -> tuple[Path, Path, Path, Path]:
        nemo_bin = find_nemo_speech_bin()
        paths = find_magpie_model_paths()
        if not nemo_bin or not paths["magpie_model"] or not paths["codec_model"] or not paths["tokenizer_dir"]:
            env = inspect_runtime(profile="magpie")
            raise MissingDependenciesError(
                {
                    "status": "missing_dependencies",
                    "profile": "magpie",
                    "missing": env["missing_dependencies"],
                    "recommended_tool_call": "setup_dependencies(profile='magpie')",
                    "agent_guidance": env["agent_guidance"]
                    or "Call setup_dependencies(profile='magpie') to install NeMo-Speech.cpp and pull Magpie 357M.",
                }
            )
        return nemo_bin, paths["magpie_model"], paths["codec_model"], paths["tokenizer_dir"]

    def _apply_speed_atempo(self, wav_path: Path, speed: float) -> Path:
        if abs(speed - 1.0) <= 0.02:
            return wav_path
        ffmpeg_bin, _ = find_ffmpeg_bin()
        if not ffmpeg_bin:
            return wav_path
        clamped = max(0.5, min(2.0, float(speed)))
        out_path = wav_path.with_name(wav_path.stem + "_spd.wav")
        proc = subprocess.run(
            [
                ffmpeg_bin,
                "-y",
                "-hide_banner",
                "-loglevel",
                "error",
                "-i",
                str(wav_path),
                "-filter:a",
                f"atempo={clamped:.3f}",
                str(out_path),
            ],
            capture_output=True,
        )
        return out_path if proc.returncode == 0 and out_path.exists() else wav_path

    def synthesize(
        self,
        text: str,
        *,
        voice: str = "Aria",
        speed: float = 1.0,
        language: str = "en-US",
    ) -> SynthesisResult:
        t0 = time.monotonic()
        nemo_bin, magpie_gguf, codec_gguf, tokenizer_dir = self._locate()
        eff_voice = (voice or "Aria").strip()
        eff_lang = MAGPIE_LANG_MAP.get((language or "en-US").strip().lower(), language or "en-US")
        # Resolve exact v2607 speaker index from speakers.json when available
        speaker_idx: int | None = None
        if eff_voice.isdigit():
            speaker_idx = int(eff_voice)
        else:
            for sp_file in tokenizer_dir.glob("*speakers.json"):
                try:
                    sp_map = json.loads(sp_file.read_text(encoding="utf-8"))
                    for k, v in sp_map.items():
                        if str(k).casefold() == eff_voice.casefold():
                            speaker_idx = int(v)
                            break
                except Exception:
                    pass
                if speaker_idx is not None:
                    break
        chunks = chunk_text(text, max_chunk_chars=360)
        if not chunks:
            return SynthesisResult(
                samples=np.zeros(0, dtype=np.float32),
                sample_rate=22050,
                engine="magpie",
                profile="magpie",
                voice=eff_voice,
                model=magpie_gguf.name,
                synthesis_seconds=0.0,
                duration_seconds=0.0,
            )

        pieces: list[np.ndarray] = []
        sr = 22050
        for idx, chunk in enumerate(chunks):
            with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
                tmp_wav = Path(tmp.name)
            spd_wav: Path | None = None
            try:
                voice_args = ["--speaker", str(speaker_idx)] if speaker_idx is not None else ["--voice", eff_voice]
                cmd = [
                    str(nemo_bin),
                    "synthesize",
                    chunk,
                    "--magpie-model",
                    str(magpie_gguf),
                    "--codec-model",
                    str(codec_gguf),
                    "--tokenizer-dir",
                    str(tokenizer_dir),
                    *voice_args,
                    "--language",
                    eff_lang,
                    "--device",
                    "auto",
                    "--no-warmup",
                    "--force",
                    "-o",
                    str(tmp_wav),
                ]
                proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
                if proc.returncode != 0 or not tmp_wav.exists() or tmp_wav.stat().st_size < 100:
                    raise RuntimeError(
                        f"nemo-speech synthesize failed (rc={proc.returncode}): {(proc.stderr or proc.stdout)[-500:]}"
                    )
                final_wav = self._apply_speed_atempo(tmp_wav, speed)
                if final_wav != tmp_wav:
                    spd_wav = final_wav
                samples, sr = load_audio_file(final_wav)
                if samples.ndim > 1:
                    samples = samples.mean(axis=1)
                pieces.append(samples)
                if idx < len(chunks) - 1:
                    pieces.append(np.zeros(int(sr * 0.12), dtype=np.float32))
            finally:
                tmp_wav.unlink(missing_ok=True)
                if spd_wav is not None:
                    spd_wav.unlink(missing_ok=True)

        full = np.concatenate(pieces) if len(pieces) > 1 else pieces[0]
        elapsed = time.monotonic() - t0
        dur = float(full.shape[0]) / float(sr) if sr > 0 else 0.0
        return SynthesisResult(
            samples=full,
            sample_rate=int(sr),
            engine="magpie",
            profile="magpie",
            voice=eff_voice,
            model=magpie_gguf.name,
            synthesis_seconds=round(elapsed, 3),
            duration_seconds=round(dur, 3),
        )


class Qwen3Engine:
    """High-quality GPU neural TTS engine backed by a warm isolated Qwen3-TTS subprocess worker."""

    def __init__(self, idle_unload_seconds: int = 300) -> None:
        self._lock = threading.Lock()
        self._proc: subprocess.Popen[str] | None = None
        self._last_used: float = 0.0
        self._idle_unload_seconds = idle_unload_seconds
        self._loaded_model_id: str | None = None
        self._loaded_alias: str | None = None
        self._device: str | None = None
        self._reaper = threading.Thread(target=self._idle_reaper, name="qwen-vram-reaper", daemon=True)
        self._reaper.start()

    def _alias_for_model_id(self, model_id: str | None) -> str | None:
        if not model_id:
            return None
        for alias, repo in QWEN_MODELS.items():
            if repo == model_id or alias == model_id:
                return alias
        return model_id

    def _register_mm_async(self, model_id: str, alias: str, pid: int | None) -> None:
        est_mb = int(QWEN_MODEL_CATALOG.get(alias, {}).get("estimated_vram_mb") or 5200)
        threading.Thread(
            target=lambda: register_external_tts_model(model_name=model_id, pid=pid, vram_mb=est_mb),
            daemon=True,
            name="qwen-mm-reg",
        ).start()

    def _idle_reaper(self) -> None:
        while True:
            time.sleep(15.0)
            with self._lock:
                if (
                    self._proc is not None
                    and self._proc.poll() is None
                    and self._idle_unload_seconds > 0
                    and self._last_used > 0
                    and (time.monotonic() - self._last_used) > self._idle_unload_seconds
                ):
                    self._shutdown_locked()

    def _ensure_worker_locked(self) -> subprocess.Popen[str]:
        if self._proc is not None and self._proc.poll() is None:
            return self._proc

        py = get_quality_python()
        if py is None:
            env = inspect_runtime(profile="quality")
            raise MissingDependenciesError(
                {
                    "status": "missing_dependencies",
                    "profile": "quality",
                    "missing": env["missing_dependencies"],
                    "recommended_tool_call": "setup_dependencies(profile='quality')",
                    "agent_guidance": (
                        "High-quality Qwen3-TTS GPU runtime is not installed yet. "
                        "Call setup_dependencies(profile='quality') to create the isolated CUDA venv and install qwen-tts."
                    ),
                }
            )

        worker_script = Path(__file__).resolve().parent / "qwen_worker.py"
        self._proc = subprocess.Popen(
            [str(py), str(worker_script)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=sys.stderr,
            text=True,
            encoding="utf-8",
            bufsize=1,
        )
        assert self._proc.stdout is not None
        ready_line = self._proc.stdout.readline()
        if not ready_line:
            rc = self._proc.poll()
            self._proc = None
            raise RuntimeError(f"Qwen3-TTS worker exited immediately (code={rc}).")
        ready = json.loads(ready_line)
        if not ready.get("ok"):
            self._shutdown_locked()
            raise RuntimeError(f"Qwen3-TTS worker failed to initialize: {ready}")
        self._last_used = time.monotonic()
        return self._proc

    def _shutdown_locked(self) -> None:
        proc = self._proc
        self._proc = None
        self._loaded_model_id = None
        self._loaded_alias = None
        self._device = None
        if proc is None:
            return
        try:
            if proc.poll() is None and proc.stdin is not None:
                proc.stdin.write(json.dumps({"cmd": "shutdown"}) + "\n")
                proc.stdin.flush()
                proc.wait(timeout=5)
        except Exception:
            try:
                proc.terminate()
                proc.wait(timeout=3)
            except Exception:
                proc.kill()

    def unload(self) -> dict[str, Any]:
        with self._lock:
            was_running = self._proc is not None and self._proc.poll() is None
            prev_model = self._loaded_model_id
            self._shutdown_locked()
            return {"unloaded": True, "was_running": was_running, "previous_model": prev_model}

    def status(self) -> dict[str, Any]:
        is_warm = self._proc is not None and self._proc.poll() is None
        if not is_warm:
            return {
                "warm": False,
                "pid": None,
                "loaded_model_id": None,
                "loaded_alias": None,
                "device": None,
                "idle_unload_seconds": self._idle_unload_seconds,
                "seconds_since_use": None,
            }
        return {
            "warm": True,
            "pid": self._proc.pid if self._proc else None,
            "loaded_model_id": self._loaded_model_id,
            "loaded_alias": self._loaded_alias,
            "device": self._device,
            "idle_unload_seconds": self._idle_unload_seconds,
            "seconds_since_use": round(max(0.0, time.monotonic() - self._last_used), 1) if self._last_used else None,
        }

    def warm_load(self, model_alias: str = "1.7b-custom", *, reclaim_vram: bool = False) -> dict[str, Any]:
        """Warm-load a Qwen3-TTS model into VRAM after coordinating with Roshi's Model Manager."""
        alias = (model_alias or "1.7b-custom").strip().lower()
        if alias not in QWEN_MODELS:
            raise ValueError(f"Unknown Qwen3-TTS model '{model_alias}'. Choose one of: {', '.join(QWEN_MODELS)}")
        model_id = QWEN_MODELS[alias]
        needed_mb = int(QWEN_MODEL_CATALOG.get(alias, {}).get("estimated_vram_mb") or 5200)

        # Coordinate with Model Manager if online
        mm = get_model_manager_status()
        if mm and isinstance(mm.get("hardware"), dict):
            hw = mm["hardware"]
            vram_total = int(hw.get("vram_total_mb") or 0)
            vram_free = int(hw.get("vram_free_mb") or 0)
            # If switching away from an already-loaded Qwen model, its VRAM will be freed inside worker
            cur_alias = self._loaded_alias
            reusable_mb = int(QWEN_MODEL_CATALOG.get(cur_alias, {}).get("estimated_vram_mb") or 0) if cur_alias else 0
            effective_free = vram_free + (reusable_mb if cur_alias != alias else 0)
            headroom_mb = 1024
            if vram_total > 0 and effective_free < (needed_mb + headroom_mb):
                if reclaim_vram:
                    request_model_manager_reclaim(unload_managed=True, unload_ollama=True, dry_run=False)
                    mm2 = get_model_manager_status(force=True)
                    if mm2 and isinstance(mm2.get("hardware"), dict):
                        effective_free = int(mm2["hardware"].get("vram_free_mb") or 0) + reusable_mb
                if effective_free < (needed_mb + headroom_mb):
                    return {
                        "status": "insufficient_vram",
                        "model_alias": alias,
                        "model_id": model_id,
                        "needed_vram_mb": needed_mb,
                        "vram_free_mb": vram_free,
                        "vram_total_mb": vram_total,
                        "managed_instances": mm.get("managed_instances") or [],
                        "model_manager_url": MODEL_MANAGER_URL,
                        "suggestion": "Unload idle models in Model Manager or click 'Reclaim VRAM & Load'.",
                    }

        with self._lock:
            proc = self._ensure_worker_locked()
            assert proc.stdin is not None and proc.stdout is not None
            proc.stdin.write(json.dumps({"cmd": "load", "model_id": model_id}) + "\n")
            proc.stdin.flush()
            resp_line = proc.stdout.readline()
            if not resp_line:
                self._shutdown_locked()
                raise RuntimeError("Qwen3-TTS worker closed unexpectedly while loading model.")
            resp = json.loads(resp_line)
            if not resp.get("ok"):
                raise RuntimeError(f"Qwen3-TTS load failed: {resp.get('error')}")
            self._loaded_model_id = str(resp.get("loaded_model") or model_id)
            self._loaded_alias = self._alias_for_model_id(self._loaded_model_id)
            self._device = str(resp.get("device") or "cuda:0")
            self._last_used = time.monotonic()
            pid = proc.pid

        self._register_mm_async(model_id, alias, pid)
        st = self.status()
        st["status"] = "ok"
        st["load_seconds"] = resp.get("load_seconds")
        return st

    def synthesize(
        self,
        text: str,
        *,
        mode: str = "custom_voice",
        model_size: str = "1.7b",
        speaker: str = "Ryan",
        language: str = "English",
        instruct: str = "",
        voice_description: str = "",
        ref_audio: str = "",
        ref_text: str = "",
    ) -> SynthesisResult:
        t0 = time.monotonic()
        size = "0.6b" if str(model_size).lower().startswith("0.6") else "1.7b"
        if mode == "voice_design":
            model_id = QWEN_MODELS["1.7b-design"]
        elif mode == "voice_clone":
            model_id = QWEN_MODELS[f"{size}-base"]
        else:
            model_id = QWEN_MODELS[f"{size}-custom"]

        qwen_lang = QWEN_LANG_MAP.get((language or "Auto").strip().lower(), language or "Auto")
        chunks = chunk_text(text, max_chunk_chars=450)
        if not chunks:
            return SynthesisResult(
                samples=np.zeros(0, dtype=np.float32),
                sample_rate=24000,
                engine="qwen3",
                profile=mode,
                voice=speaker,
                model=model_id,
                synthesis_seconds=0.0,
                duration_seconds=0.0,
            )

        pieces: list[np.ndarray] = []
        sr = 24000
        with self._lock:
            proc = self._ensure_worker_locked()
            assert proc.stdin is not None and proc.stdout is not None
            for idx, chunk in enumerate(chunks):
                with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
                    tmp_wav = Path(tmp.name)
                try:
                    req = {
                        "cmd": "synthesize",
                        "mode": mode,
                        "model_id": model_id,
                        "text": chunk,
                        "language": qwen_lang,
                        "speaker": speaker,
                        "instruct": instruct or voice_description,
                        "voice_description": voice_description,
                        "ref_audio": ref_audio,
                        "ref_text": ref_text,
                        "output_wav": str(tmp_wav),
                    }
                    proc.stdin.write(json.dumps(req, ensure_ascii=False) + "\n")
                    proc.stdin.flush()
                    resp_line = proc.stdout.readline()
                    if not resp_line:
                        self._shutdown_locked()
                        raise RuntimeError("Qwen3-TTS worker closed unexpectedly during synthesis.")
                    resp = json.loads(resp_line)
                    if not resp.get("ok"):
                        raise RuntimeError(f"Qwen3-TTS synthesis failed: {resp.get('error')}")
                    samples, sr = load_audio_file(tmp_wav)
                    if samples.ndim > 1:
                        samples = samples.mean(axis=1)
                    pieces.append(samples)
                    if idx < len(chunks) - 1:
                        pieces.append(np.zeros(int(sr * 0.14), dtype=np.float32))
                finally:
                    try:
                        tmp_wav.unlink(missing_ok=True)
                    except OSError:
                        pass
            self._loaded_model_id = model_id
            self._loaded_alias = self._alias_for_model_id(model_id)
            self._device = str(resp.get("device") or self._device or "cuda:0")
            self._last_used = time.monotonic()
            pid = proc.pid

        self._register_mm_async(model_id, self._loaded_alias or "1.7b-custom", pid)

        full = np.concatenate(pieces) if len(pieces) > 1 else pieces[0]
        elapsed = time.monotonic() - t0
        dur = float(full.shape[0]) / float(sr) if sr > 0 else 0.0
        profile_name = {"custom_voice": "quality", "voice_design": "design", "voice_clone": "clone"}.get(mode, "quality")
        return SynthesisResult(
            samples=full,
            sample_rate=int(sr),
            engine="qwen3",
            profile=profile_name,
            voice=speaker if mode == "custom_voice" else mode,
            model=model_id,
            synthesis_seconds=round(elapsed, 3),
            duration_seconds=round(dur, 3),
        )


class SpeechService:
    """High-level speech service coordinating settings, profiles, engines, chimes, and playback queue."""

    def __init__(self, config_store: ConfigStore | None = None) -> None:
        self.config = config_store or ConfigStore()
        settings = self.config.load_settings()
        self.system_engine = SystemEngine()
        self.kokoro_engine = KokoroEngine()
        self.magpie_engine = MagpieEngine()
        self.qwen_engine = Qwen3Engine(idle_unload_seconds=settings.idle_unload_seconds)
        self.player = AudioPlaybackQueue()

    def synthesize(
        self,
        text: str,
        *,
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
        kokoro_variant: str | None = None,
        clean_markdown: bool | None = None,
        max_chars: int | None = None,
        allow_fallback: bool | None = None,
    ) -> SynthesisResult:
        settings = self.config.load_settings()
        vp: VoiceProfile | None = self.config.get_profile(voice_profile) if voice_profile else None

        eff_profile = (profile or (vp.profile if vp else "") or settings.default_profile or "fast").lower().strip()
        if ref_audio:
            eff_profile = "clone"
        elif voice_description and eff_profile not in ("clone",):
            eff_profile = "design"

        eff_speed = speed if speed is not None else (vp.speed if vp else settings.default_speed)
        eff_clean = settings.clean_markdown if clean_markdown is None else clean_markdown
        eff_max = max_chars if max_chars is not None else 0
        eff_fallback = settings.allow_fallback if allow_fallback is None else allow_fallback

        spoken_text = clean_for_speech(text, max_chars=eff_max) if eff_clean else (text or "").strip()
        if not spoken_text:
            return SynthesisResult(
                samples=np.zeros(0, dtype=np.float32),
                sample_rate=24000,
                engine="none",
                profile=eff_profile,
                voice="",
                model="",
                synthesis_seconds=0.0,
                duration_seconds=0.0,
            )

        if eff_profile in ("quality", "design", "clone"):
            eff_voice = voice or (vp.voice if vp and vp.engine == "qwen3" else "") or settings.default_quality_voice
            eff_lang = language or (vp.language if vp and vp.engine == "qwen3" else "English")
            eff_instruct = instruct if instruct is not None else (vp.instruct if vp else "")
            eff_desc = voice_description if voice_description is not None else (vp.voice_description if vp else "")
            raw_ref = ref_audio or (vp.ref_audio if vp else "")
            eff_ref_audio = self.resolve_reference_clip_path(raw_ref) if raw_ref else ""
            eff_ref_text = ref_text if ref_text is not None else (vp.ref_text if vp else "")
            mode = {"quality": "custom_voice", "design": "voice_design", "clone": "voice_clone"}[eff_profile]
            try:
                return self.qwen_engine.synthesize(
                    spoken_text,
                    mode=mode,
                    model_size=quality_model or settings.default_quality_model,
                    speaker=eff_voice,
                    language=eff_lang,
                    instruct=eff_instruct,
                    voice_description=eff_desc,
                    ref_audio=eff_ref_audio,
                    ref_text=eff_ref_text,
                )
            except MissingDependenciesError:
                if not eff_fallback:
                    raise
                # Transparently degrade to fast Kokoro -> instant System
                res = self.synthesize(
                    spoken_text,
                    profile="fast",
                    voice=settings.default_voice,
                    speed=eff_speed,
                    clean_markdown=False,
                    allow_fallback=True,
                )
                res.fallback_note = (
                    "Qwen3-TTS quality engine is not installed yet; fell back to "
                    f"'{res.profile}' ({res.engine}). Call setup_dependencies(profile='quality') to enable Qwen3-TTS."
                )
                return res

        if eff_profile in ("magpie", "nemo", "balanced"):
            eff_voice = voice or (vp.voice if vp and vp.engine == "magpie" else "") or settings.default_magpie_voice
            eff_lang = language or (vp.language if vp and vp.engine == "magpie" else "") or settings.default_magpie_language
            try:
                return self.magpie_engine.synthesize(
                    spoken_text,
                    voice=eff_voice,
                    speed=eff_speed,
                    language=eff_lang,
                )
            except MissingDependenciesError:
                if not eff_fallback:
                    raise
                res = self.synthesize(
                    spoken_text,
                    profile="fast",
                    voice=settings.default_voice,
                    speed=eff_speed,
                    clean_markdown=False,
                    allow_fallback=True,
                )
                res.fallback_note = (
                    "NVIDIA Magpie TTS (NeMo-Speech.cpp) is not installed yet; fell back to "
                    f"'{res.profile}' ({res.engine}). Call setup_dependencies(profile='magpie') to enable Magpie."
                )
                return res

        if eff_profile == "fast":
            eff_voice = voice or (vp.voice if vp and vp.engine == "kokoro" else "") or settings.default_voice
            eff_lang = language or (vp.language if vp and vp.engine == "kokoro" else "")
            try:
                return self.kokoro_engine.synthesize(
                    spoken_text,
                    voice=eff_voice,
                    speed=eff_speed,
                    language=eff_lang or None,
                    kokoro_variant=kokoro_variant,
                )
            except MissingDependenciesError:
                if not eff_fallback:
                    raise
                res = self.system_engine.synthesize(spoken_text, speed=eff_speed)
                res.fallback_note = (
                    "Kokoro-82M fast models are not downloaded yet; fell back to instant OS speech. "
                    "Call setup_dependencies(profile='fast') to enable Kokoro-82M."
                )
                return res

        # Instant OS native engine
        eff_voice = voice or (vp.voice if vp and vp.engine == "system" else "")
        return self.system_engine.synthesize(spoken_text, voice=eff_voice, speed=eff_speed)

    def speak(
        self,
        text: str,
        *,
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
        kokoro_variant: str | None = None,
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
        dedupe_key: str = "",
    ) -> dict[str, Any]:
        settings = self.config.load_settings()
        suppressed, reason = self.config.should_suppress(
            priority=priority,
            dedupe_key=dedupe_key,
            settings=settings,
        )
        if suppressed:
            return {"status": "suppressed", "reason": reason, "spoken": False}

        vp = self.config.get_profile(voice_profile) if voice_profile else None
        eff_chime = chime if chime is not None else (vp.chime if vp else "")

        res = self.synthesize(
            text,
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
            kokoro_variant=kokoro_variant,
            clean_markdown=clean_markdown,
            max_chars=settings.max_spoken_chars,
            allow_fallback=allow_fallback,
        )

        audio = prepend_chime(res.samples, res.sample_rate, eff_chime)
        saved_info = None
        if save_path:
            saved_info = save_audio_file(audio, res.sample_rate, Path(save_path), audio_format=audio_format)

        eff_vol = settings.volume if volume is None else volume
        eff_dev = settings.default_device if device is None else device
        play_info = self.player.enqueue(
            audio,
            res.sample_rate,
            volume=eff_vol,
            device=eff_dev,
            priority=priority,
            interrupt=interrupt,
            wait=wait,
            label=(text or "")[:80],
        )
        return {
            "status": "ok",
            "spoken": True,
            "engine": res.engine,
            "profile": res.profile,
            "voice": res.voice,
            "model": res.model,
            "chime": eff_chime or "none",
            "synthesis_seconds": res.synthesis_seconds,
            "duration_seconds": play_info["duration_seconds"],
            "playback": play_info,
            "saved_file": saved_info,
            "fallback_note": res.fallback_note or None,
        }

    def notify(
        self,
        event_type: str = "attention",
        message: str = "",
        *,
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
        ev = (event_type or "attention").strip().lower()
        eff_chime = chime if chime is not None else EVENT_DEFAULT_CHIME.get(ev, "attention")
        eff_priority = priority or ("urgent" if ev in ("error", "alert") else "high" if ev in ("attention", "question") else "normal")
        eff_vp = voice_profile or ("alert" if ev in ("error", "alert") else "attention" if ev in ("attention", "question") else None)

        spoken = message.strip()
        if title and spoken and not spoken.lower().startswith(title.lower()):
            spoken = f"{title}. {spoken}"
        elif title and not spoken:
            spoken = title

        dedupe_key = f"notify:{ev}:{spoken[:120]}"
        if chime_only or not spoken:
            settings = self.config.load_settings()
            suppressed, reason = self.config.should_suppress(priority=eff_priority, dedupe_key=dedupe_key, settings=settings)
            if suppressed:
                return {"status": "suppressed", "reason": reason, "played": False}
            wav = synthesize_chime(eff_chime or "attention")
            play_info = self.player.enqueue(
                wav,
                24000,
                volume=settings.volume if volume is None else volume,
                device=settings.default_device if device is None else device,
                priority=eff_priority,
                interrupt=interrupt,
                wait=wait,
                label=f"chime:{eff_chime}",
            )
            return {"status": "ok", "event_type": ev, "chime": eff_chime, "chime_only": True, "playback": play_info}

        res = self.speak(
            spoken,
            profile=profile,
            voice_profile=eff_vp,
            voice=voice,
            chime=eff_chime,
            priority=eff_priority,
            interrupt=interrupt,
            wait=wait,
            device=device,
            volume=volume,
            dedupe_key=dedupe_key,
        )
        res["event_type"] = ev
        return res

    def generate_audio_file(
        self,
        text: str,
        *,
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
        kokoro_variant: str | None = None,
        chime: str | None = None,
        clean_markdown: bool = False,
        play: bool = False,
        wait: bool = False,
        allow_fallback: bool = False,
    ) -> dict[str, Any]:
        res = self.synthesize(
            text,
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
            kokoro_variant=kokoro_variant,
            clean_markdown=clean_markdown,
            max_chars=0,
            allow_fallback=allow_fallback,
        )
        audio = prepend_chime(res.samples, res.sample_rate, chime)

        gen_dir = get_output_dir() / "generated"
        if output_path:
            out = Path(output_path)
        else:
            ts = time.strftime("%Y%m%d-%H%M%S")
            slug = re.sub(r"[^a-z0-9]+", "-", (text or "speech").lower()).strip("-")[:32] or "speech"
            out = gen_dir / f"{ts}-{res.profile}-{slug}.{audio_format.lstrip('.')}"

        saved = save_audio_file(audio, res.sample_rate, out, audio_format=audio_format)
        saved_path = Path(saved["path"])
        audio_url = None
        try:
            if saved_path.resolve().parent == gen_dir.resolve():
                audio_url = f"/api/v1/generated/{saved_path.name}"
                self._record_generation_history(
                    filename=saved_path.name,
                    engine=res.engine,
                    profile=res.profile,
                    voice=res.voice,
                    model=res.model,
                    chime=chime or "",
                    duration_seconds=saved.get("duration_seconds", 0.0),
                    synthesis_seconds=res.synthesis_seconds,
                    text_preview=(text or "").strip()[:240],
                    audio_format=saved.get("format", audio_format),
                    size_bytes=saved.get("size_bytes", 0),
                )
        except Exception:
            pass

        play_info = None
        if play:
            settings = self.config.load_settings()
            play_info = self.player.enqueue(
                audio,
                res.sample_rate,
                volume=settings.volume,
                device=settings.default_device,
                wait=wait,
                label=out.name,
            )

        return {
            "status": "ok",
            "engine": res.engine,
            "profile": res.profile,
            "voice": res.voice,
            "model": res.model,
            "synthesis_seconds": res.synthesis_seconds,
            "file": saved,
            "audio_url": audio_url,
            "played": bool(play),
            "playback": play_info,
            "fallback_note": res.fallback_note or None,
        }

    def play_audio_or_chime(
        self,
        *,
        audio_path: str | None = None,
        chime: str | None = None,
        device: str | int | None = None,
        volume: float | None = None,
        priority: str = "normal",
        interrupt: bool = False,
        wait: bool = False,
    ) -> dict[str, Any]:
        settings = self.config.load_settings()
        eff_vol = settings.volume if volume is None else volume
        eff_dev = settings.default_device if device is None else device

        if chime and not audio_path:
            wav = synthesize_chime(chime)
            play_info = self.player.enqueue(
                wav,
                24000,
                volume=eff_vol,
                device=eff_dev,
                priority=priority,
                interrupt=interrupt,
                wait=wait,
                label=f"chime:{chime}",
            )
            return {"status": "ok", "chime": chime, "playback": play_info}

        if not audio_path:
            raise ValueError("Provide either audio_path or chime.")
        p = Path(audio_path)
        samples, sr = load_audio_file(p)
        if chime:
            samples = prepend_chime(samples, sr, chime)
        play_info = self.player.enqueue(
            samples,
            sr,
            volume=eff_vol,
            device=eff_dev,
            priority=priority,
            interrupt=interrupt,
            wait=wait,
            label=p.name,
        )
        return {"status": "ok", "audio_path": str(p), "sample_rate": sr, "playback": play_info}

    def list_voices(self, engine: str = "all") -> dict[str, Any]:
        eng = (engine or "all").lower()
        out: dict[str, Any] = {
            "saved_profiles": self.config.list_profiles(),
        }
        if eng in ("all", "fast", "kokoro"):
            out["kokoro"] = {
                "voices_by_language": KOKORO_VOICES,
                "voice_blending_example": "af_heart:0.6+am_michael:0.4",
            }
        if eng in ("all", "magpie", "nemo", "balanced"):
            out["magpie"] = {
                "speakers": MAGPIE_VOICES,
                "model": "nvidia/magpie_tts_multilingual_357m (NeMo-Speech.cpp native CUDA C++)",
                "languages": ["en-US", "es-ES", "fr-FR", "de-DE", "it-IT", "vi-VN", "zh-CN", "hi-IN", "ja-JP", "pt-BR"],
            }
        if eng in ("all", "quality", "qwen3"):
            out["qwen3"] = {
                "custom_speakers": QWEN_CUSTOM_SPEAKERS,
                "supports_instruct_style": True,
                "supports_voice_design": True,
                "supports_voice_cloning": True,
            }
        if eng in ("all", "instant", "system"):
            out["system"] = {"installed_os_voices": self.system_engine.list_voices()}
        return out

    # ------------------------------------------------------------------
    # Studio Helpers: Generated History, Reference Clips, Transcription, State
    # ------------------------------------------------------------------

    _AUDIO_EXTS = {".wav", ".mp3", ".flac", ".m4a", ".ogg", ".opus"}

    def _generated_dir(self) -> Path:
        d = get_output_dir() / "generated"
        d.mkdir(parents=True, exist_ok=True)
        return d

    def _reference_dir(self) -> Path:
        d = get_output_dir() / "reference_clips"
        d.mkdir(parents=True, exist_ok=True)
        return d

    def _history_index_path(self) -> Path:
        return self._generated_dir() / ".history.json"

    def _load_history_map(self) -> dict[str, dict[str, Any]]:
        hp = self._history_index_path()
        if not hp.exists():
            return {}
        try:
            raw = json.loads(hp.read_text(encoding="utf-8"))
            if isinstance(raw, list):
                return {str(x.get("filename")): x for x in raw if isinstance(x, dict) and x.get("filename")}
            if isinstance(raw, dict):
                return {str(k): v for k, v in raw.items() if isinstance(v, dict)}
        except Exception:
            pass
        return {}

    def _record_generation_history(
        self,
        *,
        filename: str,
        engine: str,
        profile: str,
        voice: str,
        model: str,
        chime: str,
        duration_seconds: float,
        synthesis_seconds: float,
        text_preview: str,
        audio_format: str,
        size_bytes: int,
    ) -> None:
        hist = self._load_history_map()
        hist[filename] = {
            "filename": filename,
            "engine": engine,
            "profile": profile,
            "voice": voice,
            "model": model,
            "chime": chime,
            "duration_seconds": duration_seconds,
            "synthesis_seconds": synthesis_seconds,
            "text_preview": text_preview,
            "format": audio_format,
            "size_bytes": size_bytes,
            "created_at": time.time(),
        }
        # Keep up to 200 most recent entries
        if len(hist) > 200:
            ordered = sorted(hist.values(), key=lambda r: float(r.get("created_at") or 0.0), reverse=True)[:200]
            hist = {str(r["filename"]): r for r in ordered}
        _atomic_write_json(self._history_index_path(), hist)

    def _safe_filename(self, filename: str) -> str:
        clean = Path(str(filename or "")).name
        if not clean or clean in (".", "..") or "/" in filename or "\\" in filename or ".." in filename:
            raise ValueError("Invalid filename.")
        return clean

    def resolve_generated_audio_path(self, filename: str) -> Path:
        clean = self._safe_filename(filename)
        gen_dir = self._generated_dir().resolve()
        cand = (gen_dir / clean).resolve()
        if cand.parent != gen_dir or not cand.is_file() or cand.suffix.lower() not in self._AUDIO_EXTS:
            raise FileNotFoundError(f"Generated audio file not found: {clean}")
        return cand

    def list_generated_audio(self, limit: int = 80) -> list[dict[str, Any]]:
        gen_dir = self._generated_dir()
        hist = self._load_history_map()
        items: list[dict[str, Any]] = []
        files = [
            p
            for p in gen_dir.iterdir()
            if p.is_file() and not p.name.startswith(".") and p.suffix.lower() in self._AUDIO_EXTS
        ]
        files.sort(key=lambda p: p.stat().st_mtime, reverse=True)
        for p in files[: max(1, int(limit))]:
            st = p.stat()
            meta = hist.get(p.name) or {}
            dur = meta.get("duration_seconds")
            if dur is None and p.suffix.lower() == ".wav":
                try:
                    with wave.open(str(p), "rb") as wf:
                        fr = wf.getframerate()
                        if fr > 0:
                            dur = round(wf.getnframes() / float(fr), 2)
                except Exception:
                    dur = None
            items.append(
                {
                    "filename": p.name,
                    "path": str(p),
                    "url": f"/api/v1/generated/{p.name}",
                    "download_url": f"/api/v1/generated/{p.name}?download=1",
                    "format": meta.get("format") or p.suffix.lstrip(".").lower(),
                    "size_bytes": st.st_size,
                    "mtime": st.st_mtime,
                    "engine": meta.get("engine") or "",
                    "profile": meta.get("profile") or "",
                    "voice": meta.get("voice") or "",
                    "model": meta.get("model") or "",
                    "chime": meta.get("chime") or "",
                    "duration_seconds": dur,
                    "synthesis_seconds": meta.get("synthesis_seconds"),
                    "text_preview": meta.get("text_preview") or "",
                }
            )
        return items

    def delete_generated_audio(self, filename: str) -> bool:
        path = self.resolve_generated_audio_path(filename)
        path.unlink(missing_ok=True)
        hist = self._load_history_map()
        if path.name in hist:
            del hist[path.name]
            _atomic_write_json(self._history_index_path(), hist)
        return True

    def resolve_reference_clip_path(self, ref_audio: str, *, allow_arbitrary: bool = True) -> str:
        raw = str(ref_audio or "").strip()
        if not raw:
            return ""
        ref_dir = self._reference_dir().resolve()
        if "/" not in raw and "\\" not in raw and ".." not in raw:
            cand = (ref_dir / raw).resolve()
            if cand.parent == ref_dir and cand.is_file():
                return str(cand)
        p = Path(raw).expanduser()
        if allow_arbitrary and p.is_file():
            return str(p.resolve())
        cand2 = (ref_dir / p.name).resolve()
        if cand2.parent == ref_dir and cand2.is_file():
            return str(cand2)
        if not allow_arbitrary:
            raise ValueError("Reference clip must be uploaded or chosen from reference_clips for LAN requests.")
        return raw

    def list_reference_clips(self) -> list[dict[str, Any]]:
        ref_dir = self._reference_dir()
        files = [
            p
            for p in ref_dir.iterdir()
            if p.is_file() and not p.name.startswith(".") and p.suffix.lower() in self._AUDIO_EXTS
        ]
        files.sort(key=lambda p: p.stat().st_mtime, reverse=True)
        out: list[dict[str, Any]] = []
        for p in files[:60]:
            st = p.stat()
            dur = None
            if p.suffix.lower() == ".wav":
                try:
                    with wave.open(str(p), "rb") as wf:
                        fr = wf.getframerate()
                        if fr > 0:
                            dur = round(wf.getnframes() / float(fr), 2)
                except Exception:
                    dur = None
            out.append(
                {
                    "filename": p.name,
                    "path": str(p),
                    "url": f"/api/v1/reference/{p.name}",
                    "format": p.suffix.lstrip(".").lower(),
                    "size_bytes": st.st_size,
                    "duration_seconds": dur,
                    "mtime": st.st_mtime,
                }
            )
        return out

    def save_reference_clip(self, filename: str, raw_bytes: bytes) -> dict[str, Any]:
        if not raw_bytes:
            raise ValueError("Uploaded reference clip is empty.")
        if len(raw_bytes) > 25 * 1024 * 1024:
            raise ValueError("Reference audio clip exceeds 25 MB limit.")
        orig_name = Path(filename or "reference.wav").name
        ext = Path(orig_name).suffix.lower() or ".wav"
        allowed = {".wav", ".mp3", ".m4a", ".flac", ".ogg", ".opus", ".webm"}
        if ext not in allowed:
            raise ValueError(f"Unsupported reference audio format '{ext}'. Use WAV, MP3, M4A, FLAC, OGG, or WEBM.")
        stem = re.sub(r"[^a-zA-Z0-9._-]+", "_", Path(orig_name).stem).strip("._-")[:48] or "ref"
        ts = time.strftime("%Y%m%d-%H%M%S")
        ref_dir = self._reference_dir()
        target = ref_dir / f"{ts}-{stem}{ext}"
        target.write_bytes(raw_bytes)

        # Convert .webm (e.g. browser microphone capture) to clean 24kHz mono WAV for universal Qwen3/ffmpeg compatibility
        if ext == ".webm":
            wav_target = target.with_suffix(".wav")
            ffmpeg_bin, _ = find_ffmpeg_bin()
            if ffmpeg_bin:
                proc = subprocess.run(
                    [ffmpeg_bin, "-y", "-hide_banner", "-loglevel", "error", "-i", str(target), "-ac", "1", "-ar", "24000", str(wav_target)],
                    capture_output=True,
                )
                if proc.returncode == 0 and wav_target.exists():
                    target.unlink(missing_ok=True)
                    target = wav_target

        dur = None
        sr = None
        try:
            samples, sr = load_audio_file(target)
            dur = round(float(samples.shape[0]) / float(sr), 2) if sr > 0 else None
        except Exception:
            pass
        return {
            "status": "ok",
            "filename": target.name,
            "path": str(target),
            "url": f"/api/v1/reference/{target.name}",
            "format": target.suffix.lstrip(".").lower(),
            "size_bytes": target.stat().st_size,
            "duration_seconds": dur,
            "sample_rate": sr,
        }

    def delete_reference_clip(self, filename: str) -> bool:
        clean = self._safe_filename(filename)
        ref_dir = self._reference_dir().resolve()
        cand = (ref_dir / clean).resolve()
        if cand.parent != ref_dir or not cand.is_file():
            raise FileNotFoundError(f"Reference clip not found: {clean}")
        cand.unlink(missing_ok=True)
        return True

    def transcribe_reference_clip(self, ref_audio: str, *, allow_arbitrary: bool = True) -> dict[str, Any]:
        """Transcribe a reference audio clip via Roshi's Transcription MCP / NeMo-Speech ASR for higher-fidelity cloning."""
        resolved = self.resolve_reference_clip_path(ref_audio, allow_arbitrary=allow_arbitrary)
        if not resolved or not Path(resolved).is_file():
            raise FileNotFoundError("Reference audio clip not found. Upload or select a clip first.")

        tx_info = detect_transcription_mcp()
        nemo_bin = tx_info.get("nemo_speech_bin")
        if not tx_info.get("ready") or not nemo_bin:
            return {
                "status": "transcription_mcp_not_installed",
                "error": "Roshi's Transcription MCP / NeMo-Speech ASR runtime is not ready on this machine.",
                "transcription_mcp": tx_info,
            }

        samples, sr = load_audio_file(Path(resolved))
        if samples.ndim > 1:
            samples = samples.mean(axis=1)
        samples_16k = resample_linear(samples, sr, 16000)

        with tempfile.TemporaryDirectory() as td:
            wav_16k = Path(td) / "ref_16k.wav"
            out_json = Path(td) / "ref_asr.json"
            write_wav_file(wav_16k, samples_16k, 16000)

            local_app = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
            model_arg = "nvidia/parakeet-tdt-0.6b-v3"
            # Prefer cached GGUF when present for instant offline launch
            for root in (local_app / "NeMoSpeech" / "models" / "nvidia", Path.home() / ".cache" / "nemo-speech" / "models" / "nvidia"):
                ptdt = sorted((root / "parakeet-tdt-0.6b-v3").rglob("*.gguf")) if (root / "parakeet-tdt-0.6b-v3").exists() else []
                nemo_asr = sorted((root / "nemotron-3.5-asr-streaming-0.6b").rglob("*.gguf")) if (root / "nemotron-3.5-asr-streaming-0.6b").exists() else []
                if ptdt:
                    model_arg = str(ptdt[0])
                    break
                if nemo_asr:
                    model_arg = str(nemo_asr[0])
                    break

            cmd = [
                str(nemo_bin),
                "transcribe",
                str(wav_16k),
                "--model",
                model_arg,
                "--device",
                "auto",
                "--format",
                "json",
                "--force",
                "--output",
                str(out_json),
            ]
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
            if proc.returncode != 0 or not out_json.exists():
                raise RuntimeError(
                    f"Transcription failed (rc={proc.returncode}): {(proc.stderr or proc.stdout).strip()[-400:]}"
                )
            payload = json.loads(out_json.read_text(encoding="utf-8"))
            text = str(payload.get("text") or "").strip()
            if not text and isinstance(payload.get("words"), list):
                text = " ".join(str(w.get("word") or w.get("text") or "").strip() for w in payload["words"]).strip()
            return {
                "status": "ok",
                "text": text,
                "engine": "roshi-transcription-mcp / NeMo-Speech.cpp",
                "model": Path(model_arg).name if Path(model_arg).exists() else model_arg,
                "transcription_mcp": tx_info,
            }

    def get_studio_models_state(self) -> dict[str, Any]:
        """Return full live studio state for models, VRAM/Model Manager, voices, profiles, devices, and Transcription MCP."""
        rt = inspect_runtime(profile="all")
        mm_status = get_model_manager_status()
        gpu = dict(rt.get("gpu") or {})
        mm_summary: dict[str, Any] = {
            "online": mm_status is not None,
            "url": f"{MODEL_MANAGER_URL}/",
            "local_hostname": "roshi.models.local",
            "managed_instances": [],
            "vram_total_mb": gpu.get("gpu_vram_mib"),
            "vram_used_mb": gpu.get("gpu_vram_used_mib"),
            "vram_free_mb": gpu.get("gpu_vram_free_mib"),
        }
        if mm_status and isinstance(mm_status.get("hardware"), dict):
            hw = mm_status["hardware"]
            mm_summary["vram_total_mb"] = hw.get("vram_total_mb") or mm_summary["vram_total_mb"]
            mm_summary["vram_used_mb"] = hw.get("vram_used_mb") if hw.get("vram_used_mb") is not None else mm_summary["vram_used_mb"]
            mm_summary["vram_free_mb"] = hw.get("vram_free_mb") if hw.get("vram_free_mb") is not None else mm_summary["vram_free_mb"]
            mm_summary["managed_instances"] = list(mm_status.get("managed_instances") or [])
            gpus = hw.get("gpus") or []
            discrete = next((g for g in gpus if g.get("gpu_type") == "discrete"), None)
            if discrete:
                gpu["gpu_name"] = discrete.get("name") or gpu.get("gpu_name")
                gpu["gpu_vram_mib"] = discrete.get("vram_total_mb") or gpu.get("gpu_vram_mib")
                gpu["gpu_vram_used_mib"] = discrete.get("vram_used_mb")
                gpu["gpu_vram_free_mib"] = discrete.get("vram_free_mb")
                gpu["gpu_utilization_pct"] = discrete.get("utilization_pct")
                gpu["gpu_temperature_c"] = discrete.get("temperature_c")

        settings = self.config.load_settings()
        safe_settings = {k: v for k, v in settings.to_dict().items() if k != "daemon_token"}
        return {
            "status": "ok",
            "gpu": gpu,
            "model_manager": mm_summary,
            "transcription_mcp": detect_transcription_mcp(),
            "engines": rt.get("engines") or {},
            "kokoro_warm_state": self.kokoro_engine.status(),
            "qwen_warm_state": self.qwen_engine.status(),
            "voices": self.list_voices("all"),
            "languages": {
                "kokoro": list(KOKORO_VOICES.keys()),
                "magpie": ["en-US", "es-ES", "fr-FR", "de-DE", "it-IT", "vi-VN", "zh-CN", "hi-IN", "ja-JP", "pt-BR"],
                "qwen3": ["Auto", "English", "Chinese", "Japanese", "Korean", "German", "French", "Spanish", "Italian", "Portuguese", "Russian"],
            },
            "chimes": list_chimes(),
            "audio_output": rt.get("audio_output") or {},
            "ffmpeg": rt.get("ffmpeg") or {},
            "playback": self.player.status(),
            "settings": safe_settings,
            "output_dir": str(self._generated_dir()),
            "reference_dir": str(self._reference_dir()),
        }
