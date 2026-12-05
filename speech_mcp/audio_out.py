"""Local audio output, device discovery, format transcoding, and serialized priority playback queue."""

from __future__ import annotations

import itertools
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import wave
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from .chimes import synthesize_chime

PRIORITY_RANK = {
    "urgent": 0,
    "high": 1,
    "normal": 2,
    "low": 3,
}


def find_ffmpeg_bin() -> tuple[str | None, str | None]:
    """Locate ffmpeg (system PATH or bundled imageio-ffmpeg fallback)."""
    sys_bin = shutil.which("ffmpeg")
    if sys_bin:
        return sys_bin, "system"
    try:
        import imageio_ffmpeg  # type: ignore

        exe = imageio_ffmpeg.get_ffmpeg_exe()
        if exe and Path(exe).exists():
            return str(exe), "imageio-ffmpeg"
    except Exception:
        pass
    return None, None


def list_audio_output_devices() -> dict[str, Any]:
    """Return available local audio output devices and default output index."""
    try:
        import sounddevice as sd  # type: ignore

        devices = sd.query_devices()
        raw_default = sd.default.device
        try:
            default_out = raw_default[1]
        except (TypeError, IndexError):
            default_out = raw_default
        try:
            default_out = int(default_out) if default_out is not None else None
        except (TypeError, ValueError):
            default_out = None
        hostapis = sd.query_hostapis()
        out_list: list[dict[str, Any]] = []
        for idx, dev in enumerate(devices):
            if dev.get("max_output_channels", 0) > 0:
                hostapi_idx = dev.get("hostapi", 0)
                hostapi_name = hostapis[hostapi_idx]["name"] if hostapi_idx < len(hostapis) else ""
                out_list.append(
                    {
                        "index": idx,
                        "name": dev["name"],
                        "hostapi": hostapi_name,
                        "max_output_channels": dev["max_output_channels"],
                        "default_samplerate": int(dev.get("default_samplerate", 0)),
                        "is_default": idx == default_out,
                    }
                )
        return {
            "backend": "sounddevice",
            "default_output_index": int(default_out) if default_out is not None and default_out >= 0 else None,
            "devices": out_list,
        }
    except Exception as exc:
        fallback_backend = "winsound" if sys.platform == "win32" else "system"
        return {
            "backend": fallback_backend,
            "default_output_index": None,
            "devices": [],
            "note": f"sounddevice unavailable ({exc}); using {fallback_backend} fallback.",
        }


def resolve_device_arg(device: str | int | None) -> str | int | None:
    """Resolve device index or substring name to a sounddevice output device index."""
    if device is None or device == "" or str(device).lower() == "default":
        return None
    if isinstance(device, int):
        return device
    if isinstance(device, str) and device.isdigit():
        return int(device)
    try:
        info = list_audio_output_devices()
        needle = str(device).lower()
        for dev in info.get("devices", []):
            if needle in dev["name"].lower():
                return int(dev["index"])
    except Exception:
        pass
    return device


def resample_linear(samples: np.ndarray, src_sr: int, dst_sr: int) -> np.ndarray:
    """Lightweight mono linear resampler for matching chime and speech sample rates."""
    if src_sr == dst_sr or samples.size == 0:
        return samples.astype(np.float32, copy=False)
    ratio = dst_sr / float(src_sr)
    out_len = max(1, int(round(samples.shape[0] * ratio)))
    x_old = np.linspace(0.0, 1.0, num=samples.shape[0], endpoint=False)
    x_new = np.linspace(0.0, 1.0, num=out_len, endpoint=False)
    if samples.ndim == 1:
        return np.interp(x_new, x_old, samples).astype(np.float32)
    chans = [np.interp(x_new, x_old, samples[:, c]) for c in range(samples.shape[1])]
    return np.stack(chans, axis=1).astype(np.float32)


def prepend_chime(samples: np.ndarray, sample_rate: int, chime: str | None) -> np.ndarray:
    """Prepend a synthesized earcon chime to a float32 waveform."""
    if not chime or chime.strip().lower() == "none":
        return samples
    chime_wav = synthesize_chime(chime, sample_rate=sample_rate)
    if chime_wav.size == 0:
        return samples
    if samples.size == 0:
        return chime_wav
    if samples.ndim == 2:
        chime_wav = np.repeat(chime_wav[:, None], samples.shape[1], axis=1)
    return np.concatenate([chime_wav, samples.astype(np.float32, copy=False)], axis=0)


def write_wav_file(path: Path, samples: np.ndarray, sample_rate: int) -> Path:
    """Write float32 or int16 numpy audio to a 16-bit PCM WAV file using stdlib wave."""
    path.parent.mkdir(parents=True, exist_ok=True)
    arr = np.asarray(samples)
    if arr.dtype.kind == "f":
        arr = np.clip(arr, -1.0, 1.0)
        pcm = (arr * 32767.0).astype("<i2")
    else:
        pcm = arr.astype("<i2")
    channels = 1 if pcm.ndim == 1 else pcm.shape[1]
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(2)
        wf.setframerate(int(sample_rate))
        wf.writeframes(pcm.tobytes())
    return path


def save_audio_file(
    samples: np.ndarray,
    sample_rate: int,
    output_path: Path,
    audio_format: str | None = None,
) -> dict[str, Any]:
    """Save audio waveform to wav, mp3, ogg, flac, or m4a (using ffmpeg if non-WAV)."""
    fmt = (audio_format or output_path.suffix.lstrip(".") or "wav").lower().strip(".")
    if output_path.suffix.lower().lstrip(".") != fmt:
        output_path = output_path.with_suffix(f".{fmt}")
    output_path.parent.mkdir(parents=True, exist_ok=True)

    duration = float(samples.shape[0]) / float(sample_rate) if sample_rate > 0 and samples.size else 0.0

    if fmt == "wav":
        write_wav_file(output_path, samples, sample_rate)
        return {
            "path": str(output_path),
            "format": "wav",
            "sample_rate": int(sample_rate),
            "duration_seconds": round(duration, 3),
            "size_bytes": output_path.stat().st_size,
        }

    # Try soundfile directly for flac/ogg if installed
    if fmt in ("flac", "ogg"):
        try:
            import soundfile as sf  # type: ignore

            sf.write(str(output_path), samples, int(sample_rate))
            return {
                "path": str(output_path),
                "format": fmt,
                "sample_rate": int(sample_rate),
                "duration_seconds": round(duration, 3),
                "size_bytes": output_path.stat().st_size,
            }
        except Exception:
            pass

    ffmpeg_bin, _ = find_ffmpeg_bin()
    if not ffmpeg_bin:
        # Fallback to WAV so we never lose generated audio
        wav_path = output_path.with_suffix(".wav")
        write_wav_file(wav_path, samples, sample_rate)
        return {
            "path": str(wav_path),
            "format": "wav",
            "requested_format": fmt,
            "note": f"FFmpeg not found to encode .{fmt}; saved lossless .wav instead.",
            "sample_rate": int(sample_rate),
            "duration_seconds": round(duration, 3),
            "size_bytes": wav_path.stat().st_size,
        }

    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
        tmp_wav = Path(tmp.name)
    try:
        write_wav_file(tmp_wav, samples, sample_rate)
        codec_args = {
            "mp3": ["-codec:a", "libmp3lame", "-q:a", "2"],
            "ogg": ["-codec:a", "libvorbis", "-q:a", "5"],
            "opus": ["-codec:a", "libopus", "-b:a", "96k"],
            "m4a": ["-codec:a", "aac", "-b:a", "192k"],
            "flac": ["-codec:a", "flac"],
        }.get(fmt, [])
        subprocess.run(
            [ffmpeg_bin, "-y", "-hide_banner", "-loglevel", "error", "-i", str(tmp_wav), *codec_args, str(output_path)],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )
    finally:
        try:
            tmp_wav.unlink(missing_ok=True)
        except OSError:
            pass

    return {
        "path": str(output_path),
        "format": fmt,
        "sample_rate": int(sample_rate),
        "duration_seconds": round(duration, 3),
        "size_bytes": output_path.stat().st_size,
    }


def load_audio_file(audio_path: Path) -> tuple[np.ndarray, int]:
    """Load WAV/FLAC/OGG/MP3/M4A into (float32 samples, sample_rate)."""
    if not audio_path.exists():
        raise FileNotFoundError(f"Audio file not found: {audio_path}")

    # 1. Try soundfile first (fast, supports WAV/FLAC/OGG/MP3 in newer libsndfile)
    try:
        import soundfile as sf  # type: ignore

        data, sr = sf.read(str(audio_path), dtype="float32", always_2d=False)
        return np.asarray(data, dtype=np.float32), int(sr)
    except Exception:
        pass

    # 2. Try stdlib wave for plain WAV
    if audio_path.suffix.lower() == ".wav":
        with wave.open(str(audio_path), "rb") as wf:
            sr = wf.getframerate()
            ch = wf.getnchannels()
            sw = wf.getsampwidth()
            raw = wf.readframes(wf.getnframes())
        if sw == 2:
            arr = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
            if ch > 1:
                arr = arr.reshape(-1, ch)
            return arr, sr

    # 3. Decode via ffmpeg to temporary WAV
    ffmpeg_bin, _ = find_ffmpeg_bin()
    if not ffmpeg_bin:
        raise RuntimeError(f"Cannot decode {audio_path.suffix}: soundfile failed and FFmpeg is not installed.")
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
        tmp_wav = Path(tmp.name)
    try:
        subprocess.run(
            [ffmpeg_bin, "-y", "-hide_banner", "-loglevel", "error", "-i", str(audio_path), "-ar", "24000", "-ac", "1", str(tmp_wav)],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )
        return load_audio_file(tmp_wav)
    finally:
        try:
            tmp_wav.unlink(missing_ok=True)
        except OSError:
            pass


@dataclass(order=True)
class _PlaybackItem:
    priority: int
    seq: int
    samples: np.ndarray = field(compare=False)
    sample_rate: int = field(compare=False)
    volume: float = field(compare=False, default=1.0)
    device: str | int | None = field(compare=False, default=None)
    label: str = field(compare=False, default="")
    done_event: threading.Event = field(compare=False, default_factory=threading.Event)
    error: str | None = field(compare=False, default=None)


class AudioPlaybackQueue:
    """Serialized, priority-aware local audio player preventing overlapping speech."""

    def __init__(self) -> None:
        self._queue: queue.PriorityQueue[_PlaybackItem] = queue.PriorityQueue()
        self._seq = itertools.count()
        self._lock = threading.Lock()
        self._stop_current_flag = threading.Event()
        self._current_label: str = ""
        self._playing: bool = False
        self._total_played: int = 0
        self._last_error: str = ""
        self._worker = threading.Thread(target=self._run, name="roshi-speech-player", daemon=True)
        self._worker.start()

    def enqueue(
        self,
        samples: np.ndarray,
        sample_rate: int,
        *,
        volume: float = 1.0,
        device: str | int | None = None,
        priority: str = "normal",
        interrupt: bool = False,
        wait: bool = False,
        label: str = "",
    ) -> dict[str, Any]:
        if interrupt:
            self.stop(clear_queue=True)

        rank = PRIORITY_RANK.get((priority or "normal").lower(), PRIORITY_RANK["normal"])
        item = _PlaybackItem(
            priority=rank,
            seq=next(self._seq),
            samples=np.asarray(samples, dtype=np.float32),
            sample_rate=int(sample_rate),
            volume=max(0.0, min(2.0, float(volume))),
            device=device,
            label=label[:120],
        )
        self._queue.put(item)
        if wait:
            item.done_event.wait()
        duration = float(samples.shape[0]) / float(sample_rate) if sample_rate > 0 and samples.size else 0.0
        return {
            "queued": True,
            "waited": wait,
            "duration_seconds": round(duration, 3),
            "priority": priority,
            "interrupted_previous": interrupt,
            "error": item.error,
        }

    def stop(self, clear_queue: bool = True) -> dict[str, Any]:
        cleared = 0
        if clear_queue:
            while True:
                try:
                    item = self._queue.get_nowait()
                    item.done_event.set()
                    self._queue.task_done()
                    cleared += 1
                except queue.Empty:
                    break
        self._stop_current_flag.set()
        try:
            import sounddevice as sd  # type: ignore

            sd.stop()
        except Exception:
            pass
        if sys.platform == "win32":
            try:
                import winsound

                winsound.PlaySound(None, winsound.SND_PURGE)
            except Exception:
                pass
        return {"stopped": True, "cleared_queued_items": cleared}

    def status(self) -> dict[str, Any]:
        with self._lock:
            return {
                "playing": self._playing,
                "current_label": self._current_label,
                "queued_items": self._queue.qsize(),
                "total_played": self._total_played,
                "last_error": self._last_error,
            }

    def _play_now(self, item: _PlaybackItem) -> None:
        if item.samples.size == 0:
            return
        wav = item.samples * item.volume
        wav = np.clip(wav, -1.0, 1.0).astype(np.float32, copy=False)

        # Preferred path: sounddevice (supports device selection, low latency, instant stop)
        try:
            import sounddevice as sd  # type: ignore

            dev = resolve_device_arg(item.device)
            sd.play(wav, samplerate=item.sample_rate, device=dev, blocking=False)
            duration = float(wav.shape[0]) / float(item.sample_rate)
            deadline = time.monotonic() + duration + 0.15
            while time.monotonic() < deadline:
                if self._stop_current_flag.is_set():
                    sd.stop()
                    return
                stream = sd.get_stream()
                if stream is None or not stream.active:
                    break
                time.sleep(0.02)
            return
        except Exception as sd_exc:
            # Windows fallback: winsound
            if sys.platform == "win32":
                import winsound

                with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
                    tmp_path = Path(tmp.name)
                try:
                    write_wav_file(tmp_path, wav, item.sample_rate)
                    winsound.PlaySound(str(tmp_path), winsound.SND_FILENAME)
                finally:
                    try:
                        tmp_path.unlink(missing_ok=True)
                    except OSError:
                        pass
                return
            # macOS fallback: afplay
            if sys.platform == "darwin" and shutil.which("afplay"):
                with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
                    tmp_path = Path(tmp.name)
                try:
                    write_wav_file(tmp_path, wav, item.sample_rate)
                    subprocess.run(["afplay", str(tmp_path)], check=False)
                finally:
                    tmp_path.unlink(missing_ok=True)
                return
            # Linux fallback: aplay/paplay
            player = shutil.which("paplay") or shutil.which("aplay")
            if player:
                with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
                    tmp_path = Path(tmp.name)
                try:
                    write_wav_file(tmp_path, wav, item.sample_rate)
                    subprocess.run([player, str(tmp_path)], check=False)
                finally:
                    tmp_path.unlink(missing_ok=True)
                return
            raise RuntimeError(f"No working local audio playback backend found ({sd_exc}).") from sd_exc

    def _run(self) -> None:
        while True:
            item = self._queue.get()
            self._stop_current_flag.clear()
            with self._lock:
                self._playing = True
                self._current_label = item.label
            try:
                self._play_now(item)
                with self._lock:
                    self._total_played += 1
            except Exception as exc:
                item.error = str(exc)
                with self._lock:
                    self._last_error = str(exc)
            finally:
                with self._lock:
                    self._playing = False
                    self._current_label = ""
                item.done_event.set()
                self._queue.task_done()
