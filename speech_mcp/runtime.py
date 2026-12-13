"""Runtime discovery, GPU detection, model downloads, and isolated venv provisioning for Roshi's Speech MCP."""

from __future__ import annotations

import os
import platform
import shutil
import subprocess
import sys
import urllib.request
import venv
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from .audio_out import find_ffmpeg_bin, list_audio_output_devices
from .config import get_cache_dir

KOKORO_RELEASE_BASE = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.1"
KOKORO_ASSETS = {
    "kokoro-v1.0.onnx": {
        "url": f"{KOKORO_RELEASE_BASE}/kokoro-v1.0.onnx",
        "min_bytes": 300_000_000,
        "role": "Fast neural TTS model (fp32 full quality, 82M params)",
    },
    "kokoro-v1.0.fp16.onnx": {
        "url": f"{KOKORO_RELEASE_BASE}/kokoro-v1.0.fp16.onnx",
        "min_bytes": 150_000_000,
        "role": "Fast neural TTS model (fp16 compact)",
    },
    "kokoro-v1.0.int8.onnx": {
        "url": f"{KOKORO_RELEASE_BASE}/kokoro-v1.0.int8.onnx",
        "min_bytes": 90_000_000,
        "role": "Ultra-fast quantized CPU neural TTS model (int8)",
    },
    "voices-v1.0.bin": {
        "url": f"{KOKORO_RELEASE_BASE}/voices-v1.0.bin",
        "min_bytes": 20_000_000,
        "role": "Kokoro v1.0 voice bank (50+ English & multilingual voices)",
    },
}

QWEN_MODELS = {
    "0.6b-custom": "Qwen/Qwen3-TTS-12Hz-0.6B-CustomVoice",
    "1.7b-custom": "Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice",
    "1.7b-design": "Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign",
    "0.6b-base": "Qwen/Qwen3-TTS-12Hz-0.6B-Base",
    "1.7b-base": "Qwen/Qwen3-TTS-12Hz-1.7B-Base",
}

QWEN_MODEL_CATALOG: dict[str, dict[str, Any]] = {
    "1.7b-custom": {
        "alias": "1.7b-custom",
        "repo_id": "Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice",
        "label": "Qwen3-TTS 1.7B CustomVoice",
        "size_tier": "1.7b",
        "mode": "custom_voice",
        "profile": "quality",
        "supports_custom": True,
        "supports_instruct": True,
        "supports_design": False,
        "supports_cloning": False,
        "estimated_vram_mb": 5200,
        "approx_disk_gb": 3.8,
        "description": "Flagship studio voices (Ryan, Aiden, Vivian, Serena, etc.) with natural-language style & emotion prompts.",
    },
    "1.7b-base": {
        "alias": "1.7b-base",
        "repo_id": "Qwen/Qwen3-TTS-12Hz-1.7B-Base",
        "label": "Qwen3-TTS 1.7B Base (Voice Cloning)",
        "size_tier": "1.7b",
        "mode": "voice_clone",
        "profile": "clone",
        "supports_custom": False,
        "supports_instruct": False,
        "supports_design": False,
        "supports_cloning": True,
        "estimated_vram_mb": 5200,
        "approx_disk_gb": 3.8,
        "description": "Flagship 3-second zero-shot voice cloning from ref_audio (+ optional ref_text for maximum fidelity).",
    },
    "1.7b-design": {
        "alias": "1.7b-design",
        "repo_id": "Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign",
        "label": "Qwen3-TTS 1.7B Voice Design",
        "size_tier": "1.7b",
        "mode": "voice_design",
        "profile": "design",
        "supports_custom": False,
        "supports_instruct": True,
        "supports_design": True,
        "supports_cloning": False,
        "estimated_vram_mb": 5200,
        "approx_disk_gb": 3.8,
        "description": "Invent entirely new voices from plain-English persona, timbre, pace, and accent descriptions.",
    },
    "0.6b-custom": {
        "alias": "0.6b-custom",
        "repo_id": "Qwen/Qwen3-TTS-12Hz-0.6B-CustomVoice",
        "label": "Qwen3-TTS 0.6B CustomVoice",
        "size_tier": "0.6b",
        "mode": "custom_voice",
        "profile": "quality",
        "supports_custom": True,
        "supports_instruct": True,
        "supports_design": False,
        "supports_cloning": False,
        "estimated_vram_mb": 2400,
        "approx_disk_gb": 1.6,
        "description": "Compact lower-VRAM CustomVoice speakers with style instructions.",
    },
    "0.6b-base": {
        "alias": "0.6b-base",
        "repo_id": "Qwen/Qwen3-TTS-12Hz-0.6B-Base",
        "label": "Qwen3-TTS 0.6B Base (Fast Clone)",
        "size_tier": "0.6b",
        "mode": "voice_clone",
        "profile": "clone",
        "supports_custom": False,
        "supports_instruct": False,
        "supports_design": False,
        "supports_cloning": True,
        "estimated_vram_mb": 2400,
        "approx_disk_gb": 1.6,
        "description": "Compact lower-VRAM zero-shot voice cloning from ref_audio + optional ref_text.",
    },
}

_QUALITY_PY_CACHE: dict[str, Any] = {"ts": 0.0, "py": None, "torch_version": None, "cuda_available": False}

NEMO_WIN_INSTALL_URL = "https://github.com/NVIDIA/NeMo-Speech.cpp/raw/main/scripts/install.ps1"
NEMO_UNIX_INSTALL_URL = "https://github.com/NVIDIA/NeMo-Speech.cpp/raw/main/scripts/install.sh"
MAGPIE_REPO = "nvidia/magpie_tts_multilingual_357m"
MAGPIE_REV = "19806879b16d3f2ccf28fb112b1bcd16a3c7923e"
NANOCODEC_REPO = "nvidia/nemo-nano-codec-22khz-1.89kbps-21.5fps"
NANOCODEC_REV = "fc00890b604aa2de298d2641ffc6c5f6caf8c4d7"


class MissingDependenciesError(RuntimeError):
    """Structured missing-dependency exception matching Roshi's Transcription MCP contract."""

    def __init__(self, payload: dict[str, Any]) -> None:
        self.payload = payload
        names = ", ".join(item.get("name", "unknown") for item in payload.get("missing", []))
        guidance = payload.get("agent_guidance", "")
        super().__init__(f"Missing required dependencies: {names}. {guidance}".strip())


def get_kokoro_models_dir() -> Path:
    return get_cache_dir() / "models" / "kokoro"


def get_quality_venv_dir() -> Path:
    env = os.environ.get("ROSHI_SPEECH_QUALITY_VENV_DIR")
    return Path(env) if env else (get_cache_dir() / "venv-quality")


def _venv_python(venv_dir: Path) -> Path:
    if sys.platform == "win32":
        return venv_dir / "Scripts" / "python.exe"
    return venv_dir / "bin" / "python"


def get_quality_python() -> Path | None:
    """Locate a Python executable with qwen-tts + torch installed (fast find_spec check)."""
    env_py = os.environ.get("ROSHI_SPEECH_QUALITY_PYTHON")
    candidates: list[Path] = []
    if env_py:
        candidates.append(Path(env_py))
    candidates.append(_venv_python(get_quality_venv_dir()))
    candidates.append(Path(sys.executable))

    probe = "import importlib.util, sys; sys.exit(0 if (importlib.util.find_spec('qwen_tts') and importlib.util.find_spec('torch')) else 1)"
    for py in candidates:
        if not py.exists():
            continue
        try:
            proc = subprocess.run(
                [str(py), "-c", probe],
                capture_output=True,
                text=True,
                timeout=15,
            )
            if proc.returncode == 0:
                return py
        except Exception:
            continue
    return None


def detect_gpu() -> dict[str, Any]:
    """Detect NVIDIA GPU name, live VRAM total/used/free, utilization, temperature, driver, and CUDA wheel index."""
    nvsmi = shutil.which("nvidia-smi")
    if not nvsmi:
        return {
            "has_nvidia_gpu": False,
            "gpu_name": None,
            "gpu_vram_mib": None,
            "gpu_vram_used_mib": None,
            "gpu_vram_free_mib": None,
            "gpu_utilization_pct": None,
            "gpu_temperature_c": None,
            "driver_version": None,
            "recommended_cuda_index": None,
        }
    try:
        proc = subprocess.run(
            [
                nvsmi,
                "--query-gpu=name,memory.total,memory.used,memory.free,utilization.gpu,temperature.gpu,driver_version",
                "--format=csv,noheader,nounits",
            ],
            capture_output=True,
            text=True,
            timeout=5,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            first = proc.stdout.strip().splitlines()[0]
            parts = [p.strip() for p in first.split(",")]

            def _num(idx: int) -> int | None:
                if len(parts) <= idx:
                    return None
                val = parts[idx]
                try:
                    return int(float(val))
                except (TypeError, ValueError):
                    return None

            name = parts[0] if len(parts) > 0 else "NVIDIA GPU"
            vram = _num(1)
            vram_used = _num(2)
            vram_free = _num(3)
            util = _num(4)
            temp = _num(5)
            drv = parts[6] if len(parts) > 6 else None
            # RTX 50-series (Blackwell sm_120) requires CUDA 12.8+ PyTorch wheels
            cuda_idx = "https://download.pytorch.org/whl/cu128"
            return {
                "has_nvidia_gpu": True,
                "gpu_name": name,
                "gpu_vram_mib": vram,
                "gpu_vram_used_mib": vram_used,
                "gpu_vram_free_mib": vram_free,
                "gpu_utilization_pct": util,
                "gpu_temperature_c": temp,
                "driver_version": drv,
                "recommended_cuda_index": cuda_idx,
            }
    except Exception:
        pass
    return {
        "has_nvidia_gpu": False,
        "gpu_name": None,
        "gpu_vram_mib": None,
        "gpu_vram_used_mib": None,
        "gpu_vram_free_mib": None,
        "gpu_utilization_pct": None,
        "gpu_temperature_c": None,
        "driver_version": None,
        "recommended_cuda_index": None,
    }


def _check_kokoro_runtime() -> dict[str, Any]:
    models_dir = get_kokoro_models_dir()
    pkg_ok = False
    providers: list[str] = []
    try:
        import kokoro_onnx  # type: ignore  # noqa: F401
        import onnxruntime as ort  # type: ignore

        pkg_ok = True
        providers = list(ort.get_available_providers())
    except Exception:
        pkg_ok = False

    model_files = {}
    for fname, meta in KOKORO_ASSETS.items():
        p = models_dir / fname
        exists = p.exists() and p.stat().st_size >= meta["min_bytes"]
        sz = p.stat().st_size if p.exists() else 0
        model_files[fname] = {
            "path": str(p),
            "installed": exists,
            "size_bytes": sz,
            "size_mb": round(sz / (1024 * 1024), 1) if sz else 0.0,
            "role": meta["role"],
        }

    variant_map = (
        ("fp32", "FP32 Full Quality", "kokoro-v1.0.onnx", 310),
        ("fp16", "FP16 Compact", "kokoro-v1.0.fp16.onnx", 165),
        ("int8", "INT8 Ultra-Fast CPU", "kokoro-v1.0.int8.onnx", 90),
    )
    variants = []
    for vid, vlabel, fname, approx_mb in variant_map:
        finfo = model_files[fname]
        variants.append(
            {
                "variant": vid,
                "label": vlabel,
                "filename": fname,
                "installed": finfo["installed"],
                "size_mb": finfo["size_mb"] or approx_mb,
                "approx_mb": approx_mb,
                "role": finfo["role"],
            }
        )

    default_ready = pkg_ok and model_files["kokoro-v1.0.onnx"]["installed"] and model_files["voices-v1.0.bin"]["installed"]
    any_model_ready = pkg_ok and model_files["voices-v1.0.bin"]["installed"] and any(
        model_files[k]["installed"] for k in ("kokoro-v1.0.onnx", "kokoro-v1.0.fp16.onnx", "kokoro-v1.0.int8.onnx")
    )
    return {
        "package_installed": pkg_ok,
        "onnx_providers": providers,
        "models_dir": str(models_dir),
        "files": model_files,
        "variants": variants,
        "ready": any_model_ready,
        "default_fp32_ready": default_ready,
    }


def _check_qwen_runtime() -> dict[str, Any]:
    import time as _time

    now = _time.monotonic()
    py = get_quality_python()
    cuda_available = False
    torch_version = None
    if py:
        if _QUALITY_PY_CACHE.get("py") == str(py) and (now - float(_QUALITY_PY_CACHE.get("ts") or 0.0)) < 60.0:
            torch_version = _QUALITY_PY_CACHE.get("torch_version")
            cuda_available = bool(_QUALITY_PY_CACHE.get("cuda_available"))
        else:
            try:
                proc = subprocess.run(
                    [str(py), "-c", "import torch; print(torch.__version__, torch.cuda.is_available())"],
                    capture_output=True,
                    text=True,
                    timeout=45,
                )
                if proc.returncode == 0 and proc.stdout.strip():
                    bits = proc.stdout.strip().splitlines()[-1].split()
                    torch_version = bits[0]
                    cuda_available = len(bits) > 1 and bits[1] == "True"
                    _QUALITY_PY_CACHE.update(
                        {"ts": now, "py": str(py), "torch_version": torch_version, "cuda_available": cuda_available}
                    )
            except Exception:
                pass

    hf_cache = Path(os.environ.get("HF_HUB_CACHE") or (Path.home() / ".cache" / "huggingface" / "hub"))
    cached_models: dict[str, bool] = {}
    model_details: dict[str, dict[str, Any]] = {}
    for alias, repo in QWEN_MODELS.items():
        folder = hf_cache / ("models--" + repo.replace("/", "--"))
        safetensors = list(folder.rglob("*.safetensors")) if folder.exists() else []
        cached = len(safetensors) > 0
        cached_models[alias] = cached
        disk_bytes = 0
        if cached:
            try:
                disk_bytes = sum(p.stat().st_size for p in folder.rglob("*") if p.is_file())
            except OSError:
                disk_bytes = 0
        meta = dict(QWEN_MODEL_CATALOG.get(alias, {}))
        meta["cached"] = cached
        meta["disk_gb"] = round(disk_bytes / (1024**3), 2) if disk_bytes else meta.get("approx_disk_gb", 0.0)
        model_details[alias] = meta

    return {
        "venv_dir": str(get_quality_venv_dir()),
        "python": str(py) if py else None,
        "package_installed": py is not None,
        "torch_version": torch_version,
        "cuda_available": cuda_available,
        "cached_models": cached_models,
        "model_details": model_details,
        "ready": py is not None,
    }


def _check_system_tts() -> dict[str, Any]:
    if sys.platform == "win32":
        pwsh = shutil.which("powershell") or shutil.which("pwsh")
        return {"engine": "windows-sapi", "ready": pwsh is not None, "binary": pwsh}
    if sys.platform == "darwin":
        say_bin = shutil.which("say")
        return {"engine": "macos-say", "ready": say_bin is not None, "binary": say_bin}
    espeak = shutil.which("espeak-ng") or shutil.which("espeak")
    return {"engine": "linux-espeak", "ready": espeak is not None, "binary": espeak}


def find_nemo_speech_bin() -> Path | None:
    """Locate NVIDIA NeMo-Speech.cpp binary (shared with Roshi's Transcription MCP)."""
    env_bin = os.environ.get("ROSHI_NEMO_SPEECH_BIN") or os.environ.get("NEMO_SPEECH_BIN")
    which_bin = shutil.which("nemo-speech") or shutil.which("nemo-speech.exe")
    local_app = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
    for cand in (
        env_bin,
        which_bin,
        local_app / "Programs" / "NeMoSpeech" / "bin" / "nemo-speech.exe",
        local_app / "Programs" / "NeMoSpeech" / "bin" / "nemo-speech",
        Path("/usr/local/bin/nemo-speech"),
        Path.home() / ".local" / "bin" / "nemo-speech",
    ):
        if cand and Path(cand).exists():
            return Path(cand)
    return None


def find_magpie_model_paths() -> dict[str, Path | None]:
    """Locate cached NVIDIA Magpie TTS 357M GGUF, tokenizer dir, and NanoCodec decoder GGUF."""
    local_app = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
    roots = [
        local_app / "NeMoSpeech" / "models" / "nvidia",
        Path.home() / ".cache" / "nemo-speech" / "models" / "nvidia",
    ]
    magpie_gguf: Path | None = None
    tokenizer_dir: Path | None = None
    codec_gguf: Path | None = None

    for root in roots:
        m_root = root / "magpie_tts_multilingual_357m"
        if m_root.exists():
            ggufs = sorted(m_root.rglob("*magpie*.gguf"), key=lambda p: p.stat().st_size, reverse=True)
            if ggufs and ggufs[0].stat().st_size > 100_000_000:
                magpie_gguf = ggufs[0]
                tok_cand = magpie_gguf.parent / "tokenizer"
                tokenizer_dir = tok_cand if tok_cand.exists() else magpie_gguf.parent
        c_root = root / "nemo-nano-codec-22khz-1.89kbps-21.5fps"
        if c_root.exists():
            c_ggufs = sorted(c_root.rglob("*nano*codec*.gguf"), key=lambda p: p.stat().st_size, reverse=True)
            if c_ggufs and c_ggufs[0].stat().st_size > 20_000_000:
                codec_gguf = c_ggufs[0]

    return {
        "magpie_model": magpie_gguf,
        "tokenizer_dir": tokenizer_dir,
        "codec_model": codec_gguf,
    }


def _check_magpie_runtime() -> dict[str, Any]:
    nemo_bin = find_nemo_speech_bin()
    paths = find_magpie_model_paths()
    models_ok = paths["magpie_model"] is not None and paths["codec_model"] is not None
    return {
        "nemo_speech_bin": str(nemo_bin) if nemo_bin else None,
        "magpie_model": str(paths["magpie_model"]) if paths["magpie_model"] else None,
        "tokenizer_dir": str(paths["tokenizer_dir"]) if paths["tokenizer_dir"] else None,
        "codec_model": str(paths["codec_model"]) if paths["codec_model"] else None,
        "ready": bool(nemo_bin and models_ok),
    }


def inspect_runtime(profile: str = "fast") -> dict[str, Any]:
    """Return full local speech runtime readiness report."""
    gpu = detect_gpu()
    kokoro = _check_kokoro_runtime()
    magpie = _check_magpie_runtime()
    qwen = _check_qwen_runtime()
    system_tts = _check_system_tts()
    audio = list_audio_output_devices()
    ffmpeg_bin, ffmpeg_src = find_ffmpeg_bin()

    missing: list[dict[str, Any]] = []
    if profile in ("fast", "all"):
        if not kokoro["package_installed"]:
            missing.append(
                {
                    "name": "kokoro-onnx",
                    "profile": "fast",
                    "reason": "kokoro-onnx Python package is not installed in the active environment.",
                    "manual_command": f'"{sys.executable}" -m pip install kokoro-onnx sounddevice soundfile',
                }
            )
        if not kokoro["files"]["kokoro-v1.0.onnx"]["installed"] and not kokoro["ready"]:
            missing.append(
                {
                    "name": "kokoro-v1.0.onnx",
                    "profile": "fast",
                    "reason": "Kokoro-82M ONNX weights (~325 MB) not downloaded yet.",
                    "manual_command": "Call setup_dependencies(profile='fast')",
                }
            )
        if not kokoro["files"]["voices-v1.0.bin"]["installed"]:
            missing.append(
                {
                    "name": "voices-v1.0.bin",
                    "profile": "fast",
                    "reason": "Kokoro v1.0 voice pack (~28 MB) not downloaded yet.",
                    "manual_command": "Call setup_dependencies(profile='fast')",
                }
            )

    if profile in ("magpie", "nemo", "balanced", "all"):
        if not magpie["nemo_speech_bin"]:
            missing.append(
                {
                    "name": "NeMo-Speech.cpp (nemo-speech)",
                    "profile": "magpie",
                    "reason": "NVIDIA NeMo-Speech.cpp runtime is not installed.",
                    "manual_command": "Call setup_dependencies(profile='magpie')",
                }
            )
        if not magpie["magpie_model"] or not magpie["codec_model"]:
            missing.append(
                {
                    "name": "nvidia/magpie_tts_multilingual_357m + nano-codec",
                    "profile": "magpie",
                    "reason": "NVIDIA Magpie TTS 357M GGUF and/or NanoCodec weights are not cached yet.",
                    "manual_command": "nemo-speech pull magpie (or call setup_dependencies(profile='magpie'))",
                }
            )

    if profile in ("quality", "design", "clone", "all"):
        if not qwen["package_installed"]:
            missing.append(
                {
                    "name": "qwen-tts (isolated GPU venv)",
                    "profile": "quality",
                    "reason": "Qwen3-TTS high-quality GPU engine is not installed yet (~2.5 GB CUDA PyTorch + qwen-tts).",
                    "manual_command": "Call setup_dependencies(profile='quality')",
                }
            )
        elif gpu["has_nvidia_gpu"] and not qwen["cuda_available"]:
            missing.append(
                {
                    "name": "PyTorch CUDA build (cu128)",
                    "profile": "quality",
                    "reason": "qwen-tts venv has CPU-only torch despite an NVIDIA GPU being present.",
                    "manual_command": "Call setup_dependencies(profile='quality', force_reinstall_torch=True)",
                }
            )

    if profile == "instant":
        ready = system_tts["ready"]
    elif profile == "fast":
        ready = kokoro["ready"]
    elif profile in ("magpie", "nemo", "balanced"):
        ready = magpie["ready"]
    elif profile in ("quality", "design", "clone"):
        ready = qwen["ready"]
    elif profile == "all":
        ready = kokoro["ready"] and magpie["ready"] and qwen["ready"]
    else:
        ready = kokoro["ready"] or magpie["ready"] or system_tts["ready"]

    recommended_qwen = "1.7b" if (gpu.get("gpu_vram_mib") or 0) >= 8000 else "0.6b"
    guidance = ""
    if missing:
        names = ", ".join(m["name"] for m in missing)
        guidance = (
            f"Missing dependencies for profile '{profile}': {names}. "
            f"Call setup_dependencies(profile='{profile}') to download and configure automatically."
        )

    return {
        "os_platform": f"{platform.system()} {platform.release()}",
        "python": sys.executable,
        "python_version": platform.python_version(),
        "gpu": gpu,
        "recommended_quality_model": recommended_qwen,
        "audio_output": audio,
        "ffmpeg": {"path": ffmpeg_bin, "source": ffmpeg_src},
        "engines": {
            "instant": system_tts,
            "fast": kokoro,
            "magpie": magpie,
            "quality": qwen,
        },
        "profile_checked": profile,
        "ready": ready,
        "missing_dependencies": missing,
        "agent_guidance": guidance,
    }


def download_file_atomic(url: str, dest: Path, min_bytes: int = 1024) -> dict[str, Any]:
    """Download a file atomically with progress safety and size verification."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and dest.stat().st_size >= min_bytes:
        return {"path": str(dest), "status": "already_cached", "size_bytes": dest.stat().st_size}

    tmp = dest.with_suffix(dest.suffix + ".part")
    req = urllib.request.Request(url, headers={"User-Agent": "roshi-speech-mcp/0.1.0"})
    with urllib.request.urlopen(req, timeout=180) as resp, tmp.open("wb") as out:
        shutil.copyfileobj(resp, out, length=1024 * 1024)
    size = tmp.stat().st_size
    if size < min_bytes:
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"Downloaded {dest.name} is unexpectedly small ({size} bytes < {min_bytes}).")
    os.replace(tmp, dest)
    return {"path": str(dest), "status": "downloaded", "size_bytes": size}


def download_kokoro_models(variant: str = "fp32") -> dict[str, Any]:
    """Download Kokoro-82M ONNX weights + voices-v1.0.bin into local cache."""
    model_key = {
        "fp32": "kokoro-v1.0.onnx",
        "fp16": "kokoro-v1.0.fp16.onnx",
        "int8": "kokoro-v1.0.int8.onnx",
    }.get(variant.lower(), "kokoro-v1.0.onnx")

    models_dir = get_kokoro_models_dir()
    results = {}
    for key in (model_key, "voices-v1.0.bin"):
        meta = KOKORO_ASSETS[key]
        results[key] = download_file_atomic(meta["url"], models_dir / key, min_bytes=meta["min_bytes"])
    return {"models_dir": str(models_dir), "variant": variant, "files": results}


def _find_python_for_quality_venv() -> Path:
    """Prefer Python 3.12/3.13/3.11 (compatible with PyTorch cu128 & qwen-tts)."""
    if sys.version_info < (3, 14):
        return Path(sys.executable)
    for cand in (
        shutil.which("python3.13"),
        shutil.which("python3.12"),
        shutil.which("python3.11"),
        str(Path.home() / "Miniconda3" / "python.exe"),
    ):
        if cand and Path(cand).exists():
            return Path(cand)
    return Path(sys.executable)


def ensure_dependencies(
    profile: str = "fast",
    *,
    kokoro_variant: str = "fp32",
    install_gpu_torch: bool = True,
    force_reinstall_torch: bool = False,
    preload_qwen_model: str | None = None,
) -> dict[str, Any]:
    """Automatically install missing local TTS dependencies and model weights."""
    steps: list[dict[str, Any]] = []
    gpu = detect_gpu()

    if profile in ("fast", "all"):
        # Ensure kokoro-onnx + sounddevice + soundfile in current Python env
        kokoro_status = _check_kokoro_runtime()
        if not kokoro_status["package_installed"]:
            proc = subprocess.run(
                [sys.executable, "-m", "pip", "install", "--quiet", "kokoro-onnx>=0.4.9", "sounddevice>=0.5.0", "soundfile>=0.12.0"],
                capture_output=True,
                text=True,
            )
            steps.append(
                {
                    "step": "install_kokoro_packages",
                    "ok": proc.returncode == 0,
                    "stderr_tail": proc.stderr[-400:] if proc.returncode != 0 else "",
                }
            )
        dl = download_kokoro_models(variant=kokoro_variant)
        steps.append({"step": "download_kokoro_models", "ok": True, "details": dl})

    if profile in ("magpie", "nemo", "balanced", "all"):
        nemo_bin = find_nemo_speech_bin()
        if not nemo_bin:
            if sys.platform == "win32":
                proc = subprocess.run(
                    ["powershell", "-NoProfile", "-Command", f'Invoke-RestMethod "{NEMO_WIN_INSTALL_URL}" | Invoke-Expression'],
                    capture_output=True,
                    text=True,
                )
            else:
                proc = subprocess.run(["bash", "-lc", f'curl -fsSL "{NEMO_UNIX_INSTALL_URL}" | bash'], capture_output=True, text=True)
            nemo_bin = find_nemo_speech_bin()
            steps.append({"step": "install_nemo_speech", "ok": nemo_bin is not None, "stderr_tail": proc.stderr[-400:] if not nemo_bin else ""})
        if nemo_bin and not _check_magpie_runtime()["ready"]:
            proc = subprocess.run([str(nemo_bin), "pull", "magpie"], capture_output=True, text=True)
            steps.append({"step": "pull_magpie_tts", "ok": proc.returncode == 0, "stderr_tail": proc.stderr[-400:] if proc.returncode != 0 else ""})

    if profile in ("quality", "design", "clone", "all"):
        venv_dir = get_quality_venv_dir()
        py = _venv_python(venv_dir)
        if not py.exists():
            base_py = _find_python_for_quality_venv()
            venv_dir.parent.mkdir(parents=True, exist_ok=True)
            subprocess.run([str(base_py), "-m", "venv", str(venv_dir)], check=True)
            steps.append({"step": "create_quality_venv", "ok": True, "venv_dir": str(venv_dir), "base_python": str(base_py)})

        # Upgrade pip quietly
        subprocess.run([str(py), "-m", "pip", "install", "--quiet", "--upgrade", "pip"], check=False)

        # Install CUDA PyTorch (cu128 for RTX 50-series Blackwell + modern CUDA) or CPU torch
        need_torch = force_reinstall_torch
        if not need_torch:
            chk = subprocess.run(
                [str(py), "-c", "import torch; print(torch.cuda.is_available())"],
                capture_output=True,
                text=True,
            )
            if chk.returncode != 0:
                need_torch = True
            elif install_gpu_torch and gpu["has_nvidia_gpu"] and "True" not in chk.stdout:
                need_torch = True

        if need_torch:
            cmd = [str(py), "-m", "pip", "install", "--upgrade"]
            if force_reinstall_torch:
                cmd.append("--force-reinstall")
            cmd.extend(["torch", "torchaudio"])
            if install_gpu_torch and gpu["has_nvidia_gpu"]:
                cmd.extend(["--index-url", gpu["recommended_cuda_index"] or "https://download.pytorch.org/whl/cu128"])
            proc = subprocess.run(cmd, capture_output=True, text=True)
            steps.append(
                {
                    "step": "install_pytorch",
                    "ok": proc.returncode == 0,
                    "cuda": bool(install_gpu_torch and gpu["has_nvidia_gpu"]),
                    "stderr_tail": proc.stderr[-500:] if proc.returncode != 0 else "",
                }
            )
            if proc.returncode != 0:
                return {"status": "error", "steps": steps, "runtime": inspect_runtime(profile=profile)}

        # Install qwen-tts + soundfile
        chk_qwen = subprocess.run([str(py), "-c", "import qwen_tts"], capture_output=True, text=True)
        if chk_qwen.returncode != 0:
            proc = subprocess.run(
                [str(py), "-m", "pip", "install", "qwen-tts", "soundfile", "huggingface_hub"],
                capture_output=True,
                text=True,
            )
            steps.append(
                {
                    "step": "install_qwen_tts",
                    "ok": proc.returncode == 0,
                    "stderr_tail": proc.stderr[-500:] if proc.returncode != 0 else "",
                }
            )
            if proc.returncode != 0:
                return {"status": "error", "steps": steps, "runtime": inspect_runtime(profile=profile)}

        # Optionally pre-download a Qwen3-TTS model snapshot
        if preload_qwen_model:
            repo_id = QWEN_MODELS.get(preload_qwen_model, preload_qwen_model)
            dl_env = dict(os.environ)
            dl_env["HF_HUB_DISABLE_SYMLINKS_WARNING"] = "1"
            dl_code = (
                "from huggingface_hub import snapshot_download; "
                f"print(snapshot_download({repo_id!r}, max_workers=1))"
            )
            proc = subprocess.run(
                [str(py), "-c", dl_code],
                capture_output=True,
                text=True,
                env=dl_env,
            )
            steps.append(
                {
                    "step": f"preload_{preload_qwen_model}",
                    "repo_id": repo_id,
                    "ok": proc.returncode == 0,
                    "stderr_tail": proc.stderr[-400:] if proc.returncode != 0 else "",
                }
            )

    runtime = inspect_runtime(profile=profile)
    return {
        "status": "ok" if runtime["ready"] else "partial",
        "steps": steps,
        "runtime": runtime,
    }


def pull_qwen_model(model_alias: str) -> dict[str, Any]:
    """Ensure quality runtime exists and download a specific Qwen3-TTS model snapshot."""
    alias = (model_alias or "").strip().lower()
    if alias not in QWEN_MODELS:
        raise ValueError(f"Unknown Qwen3-TTS model '{model_alias}'. Choose one of: {', '.join(QWEN_MODELS)}")
    py = get_quality_python()
    if py is None:
        return ensure_dependencies(profile="quality", preload_qwen_model=alias)
    repo_id = QWEN_MODELS[alias]
    dl_env = dict(os.environ)
    dl_env["HF_HUB_DISABLE_SYMLINKS_WARNING"] = "1"
    dl_code = (
        "from huggingface_hub import snapshot_download; "
        f"print(snapshot_download({repo_id!r}, max_workers=2))"
    )
    proc = subprocess.run([str(py), "-c", dl_code], capture_output=True, text=True, env=dl_env)
    qwen = _check_qwen_runtime()
    return {
        "status": "ok" if proc.returncode == 0 and qwen["cached_models"].get(alias) else "error",
        "model_alias": alias,
        "repo_id": repo_id,
        "cached": bool(qwen["cached_models"].get(alias)),
        "stderr_tail": proc.stderr[-500:] if proc.returncode != 0 else "",
        "qwen": qwen,
    }


def detect_transcription_mcp() -> dict[str, Any]:
    """Inspect availability of Roshi's Transcription MCP (online daemon or installed local ASR runtime)."""
    from .roshi_ecosystem import TRANSCRIPTION_URL, is_sibling_installed, is_transcription_mcp_running

    online = is_transcription_mcp_running()
    plugin_dir = Path.home() / ".gemini" / "config" / "plugins" / "roshi-transcription-mcp"
    installed = is_sibling_installed("roshi-transcription-mcp") or (plugin_dir / "diarization_mcp" / "cli.py").exists()
    nemo_bin = find_nemo_speech_bin()
    local_app = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
    asr_roots = [
        local_app / "NeMoSpeech" / "models" / "nvidia",
        Path.home() / ".cache" / "nemo-speech" / "models" / "nvidia",
    ]
    asr_cached = False
    for root in asr_roots:
        if any(
            (root / sub).exists() and any((root / sub).rglob("*.gguf"))
            for sub in ("parakeet-tdt-0.6b-v3", "nemotron-3.5-asr-streaming-0.6b", "parakeet-ctc-1.1b")
        ):
            asr_cached = True
            break
    cli_bin = shutil.which("roshi-transcription-cli")
    ready = bool(online or (installed and (nemo_bin is not None and asr_cached)) or (nemo_bin is not None and asr_cached))
    return {
        "online": online,
        "installed": installed,
        "ready": ready,
        "nemo_speech_bin": str(nemo_bin) if nemo_bin else None,
        "asr_model_cached": asr_cached,
        "cli_executable": cli_bin,
        "url": TRANSCRIPTION_URL,
        "local_hostname": "roshi.transcription.local",
    }
