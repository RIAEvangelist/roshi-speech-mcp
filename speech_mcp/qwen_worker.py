"""Persistent warm GPU worker process for Qwen3-TTS (runs inside the isolated quality venv).

Reads one JSON request per line on stdin and writes one JSON response per line on stdout.
All model download/loading logs are redirected to stderr so stdout stays clean JSONL.
"""

from __future__ import annotations

import gc
import json
import os
import sys
import time
import traceback
from pathlib import Path
from typing import Any

# Redirect any stray library printouts away from stdout during imports/loading
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
_REAL_STDOUT = sys.stdout
sys.stdout = sys.stderr


def _emit(payload: dict[str, Any]) -> None:
    _REAL_STDOUT.write(json.dumps(payload, ensure_ascii=False) + "\n")
    _REAL_STDOUT.flush()


class _QwenWorker:
    def __init__(self) -> None:
        self._loaded_model_id: str | None = None
        self._model: Any = None
        self._device: str = "cpu"
        self._dtype: Any = None

    def _ensure_model(self, model_id: str) -> Any:
        import torch  # type: ignore
        from qwen_tts import Qwen3TTSModel  # type: ignore

        if self._model is not None and self._loaded_model_id == model_id:
            return self._model

        # Free previous model cleanly before switching (e.g. CustomVoice -> VoiceDesign)
        self.unload()

        use_cuda = torch.cuda.is_available()
        self._device = "cuda:0" if use_cuda else "cpu"
        if use_cuda:
            bf16_ok = getattr(torch.cuda, "is_bf16_supported", lambda: True)()
            self._dtype = torch.bfloat16 if bf16_ok else torch.float16
        else:
            self._dtype = torch.float32

        kwargs: dict[str, Any] = {
            "device_map": self._device,
            "dtype": self._dtype,
        }
        # Use flash_attention_2 only if installed; otherwise sdpa/eager works cleanly on Windows
        try:
            import flash_attn  # type: ignore  # noqa: F401

            if use_cuda:
                kwargs["attn_implementation"] = "flash_attention_2"
        except Exception:
            if use_cuda:
                kwargs["attn_implementation"] = "sdpa"

        t0 = time.monotonic()
        try:
            self._model = Qwen3TTSModel.from_pretrained(model_id, **kwargs)
        except Exception:
            kwargs.pop("attn_implementation", None)
            self._model = Qwen3TTSModel.from_pretrained(model_id, **kwargs)

        self._loaded_model_id = model_id
        sys.stderr.write(
            f"[qwen-worker] Loaded {model_id} on {self._device} ({self._dtype}) in {time.monotonic() - t0:.2f}s\n"
        )
        sys.stderr.flush()
        return self._model

    def unload(self) -> None:
        if self._model is not None:
            del self._model
            self._model = None
            self._loaded_model_id = None
            gc.collect()
            try:
                import torch  # type: ignore

                if torch.cuda.is_available():
                    torch.cuda.empty_cache()
            except Exception:
                pass

    def synthesize(self, req: dict[str, Any]) -> dict[str, Any]:
        import numpy as np  # type: ignore
        import soundfile as sf  # type: ignore

        mode = str(req.get("mode") or "custom_voice").lower()
        model_id = str(req["model_id"])
        text = str(req["text"])
        language = str(req.get("language") or "Auto")
        out_wav = Path(req["output_wav"])
        out_wav.parent.mkdir(parents=True, exist_ok=True)

        t0 = time.monotonic()
        model = self._ensure_model(model_id)
        load_or_ready_sec = time.monotonic() - t0

        t_gen = time.monotonic()
        if mode == "custom_voice":
            speaker = str(req.get("speaker") or "Ryan")
            instruct = str(req.get("instruct") or "").strip()
            call_kwargs: dict[str, Any] = {
                "text": text,
                "language": language,
                "speaker": speaker,
            }
            if instruct:
                call_kwargs["instruct"] = instruct
            wavs, sr = model.generate_custom_voice(**call_kwargs)
        elif mode == "voice_design":
            instruct = str(req.get("instruct") or req.get("voice_description") or "Speak clearly and naturally.").strip()
            wavs, sr = model.generate_voice_design(
                text=text,
                language=language,
                instruct=instruct,
            )
        elif mode == "voice_clone":
            ref_audio = str(req.get("ref_audio") or "").strip()
            if not ref_audio:
                raise ValueError("ref_audio is required for Qwen3-TTS voice cloning.")
            ref_text = str(req.get("ref_text") or "").strip()
            clone_kwargs: dict[str, Any] = {
                "text": text,
                "language": language,
                "ref_audio": ref_audio,
            }
            if ref_text:
                clone_kwargs["ref_text"] = ref_text
            else:
                clone_kwargs["x_vector_only_mode"] = True
            wavs, sr = model.generate_voice_clone(**clone_kwargs)
        else:
            raise ValueError(f"Unsupported Qwen3-TTS mode: {mode}")

        gen_sec = time.monotonic() - t_gen
        audio = np.asarray(wavs[0], dtype=np.float32)
        sf.write(str(out_wav), audio, int(sr))
        dur = float(audio.shape[0]) / float(sr) if sr > 0 else 0.0
        return {
            "ok": True,
            "output_wav": str(out_wav),
            "sample_rate": int(sr),
            "duration_seconds": round(dur, 3),
            "model_id": model_id,
            "device": self._device,
            "load_seconds": round(load_or_ready_sec, 3),
            "generation_seconds": round(gen_sec, 3),
        }


def main() -> int:
    worker = _QwenWorker()
    _emit({"ok": True, "event": "ready", "pid": os.getpid()})
    for raw_line in sys.stdin:
        line = raw_line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
            cmd = req.get("cmd", "synthesize")
            if cmd == "ping":
                _emit({"ok": True, "loaded_model": worker._loaded_model_id, "device": worker._device})
            elif cmd == "load":
                model_id = str(req["model_id"])
                t_load = time.monotonic()
                worker._ensure_model(model_id)
                _emit(
                    {
                        "ok": True,
                        "loaded_model": worker._loaded_model_id,
                        "device": worker._device,
                        "load_seconds": round(time.monotonic() - t_load, 3),
                    }
                )
            elif cmd == "unload":
                worker.unload()
                _emit({"ok": True, "unloaded": True})
            elif cmd == "shutdown":
                worker.unload()
                _emit({"ok": True, "shutdown": True})
                break
            elif cmd == "synthesize":
                _emit(worker.synthesize(req))
            else:
                _emit({"ok": False, "error": f"Unknown command: {cmd}"})
        except Exception as exc:
            _emit(
                {
                    "ok": False,
                    "error": str(exc),
                    "traceback": traceback.format_exc()[-1500:],
                }
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
