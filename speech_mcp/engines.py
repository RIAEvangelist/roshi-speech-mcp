"""Unified local TTS engine layer: Instant (OS), Fast (Kokoro-82M ONNX), and Quality/Design/Clone (Qwen3-TTS GPU)."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from .audio_out import (
    AudioPlaybackQueue,
    find_ffmpeg_bin,
    load_audio_file,
    prepend_chime,
    save_audio_file,
)
from .chimes import EVENT_DEFAULT_CHIME, synthesize_chime
from .config import ConfigStore, SpeechSettings, VoiceProfile, get_output_dir
from .runtime import (
    QWEN_MODELS,
    MissingDependenciesError,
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

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._kokoro: Any = None
        self._model_path: Path | None = None
        self._voices_path: Path | None = None

    def _locate_files(self) -> tuple[Path, Path]:
        models_dir = get_kokoro_models_dir()
        voices_path = models_dir / "voices-v1.0.bin"
        model_path = None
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
                    "missing": env["missing_dependencies"],
                    "recommended_tool_call": "setup_dependencies(profile='fast')",
                    "agent_guidance": env["agent_guidance"] or "Call setup_dependencies(profile='fast') to download Kokoro-82M.",
                }
            )
        return model_path, voices_path

    def _ensure_loaded(self) -> Any:
        with self._lock:
            if self._kokoro is not None:
                return self._kokoro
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

            model_path, voices_path = self._locate_files()
            self._kokoro = Kokoro(str(model_path), str(voices_path))
            self._model_path = model_path
            self._voices_path = voices_path
            return self._kokoro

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
    ) -> SynthesisResult:
        t0 = time.monotonic()
        kokoro = self._ensure_loaded()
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
        self._reaper = threading.Thread(target=self._idle_reaper, name="qwen-vram-reaper", daemon=True)
        self._reaper.start()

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
            self._shutdown_locked()
            return {"unloaded": True, "was_running": was_running}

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
            self._last_used = time.monotonic()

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
            eff_ref_audio = ref_audio or (vp.ref_audio if vp else "")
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
            clean_markdown=clean_markdown,
            max_chars=0,
            allow_fallback=allow_fallback,
        )
        audio = prepend_chime(res.samples, res.sample_rate, chime)

        if output_path:
            out = Path(output_path)
        else:
            ts = time.strftime("%Y%m%d-%H%M%S")
            slug = re.sub(r"[^a-z0-9]+", "-", (text or "speech").lower()).strip("-")[:32] or "speech"
            out = get_output_dir() / "generated" / f"{ts}-{res.profile}-{slug}.{audio_format.lstrip('.')}"

        saved = save_audio_file(audio, res.sample_rate, out, audio_format=audio_format)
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
