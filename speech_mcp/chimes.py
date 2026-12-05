"""Pure-Python procedural earcon & notification chime synthesizer (zero external audio asset files)."""

from __future__ import annotations

import math
from typing import Any

import numpy as np

CHIME_SAMPLE_RATE = 24000

# Each chime is a list of (start_sec, duration_sec, freq_hz, amplitude, harmonic_ratio)
CHIME_PATTERNS: dict[str, dict[str, Any]] = {
    "attention": {
        "description": "Warm ascending two-tone chime signaling the system needs your attention.",
        "notes": [
            (0.00, 0.14, 587.33, 0.24, 0.25),  # D5
            (0.11, 0.22, 880.00, 0.26, 0.20),  # A5
        ],
    },
    "question": {
        "description": "Gentle inquisitive rising triad when an agent asks a question.",
        "notes": [
            (0.00, 0.12, 523.25, 0.22, 0.20),  # C5
            (0.10, 0.12, 659.25, 0.22, 0.20),  # E5
            (0.20, 0.22, 783.99, 0.24, 0.18),  # G5
        ],
    },
    "done": {
        "description": "Clean resolved chime signaling task completion.",
        "notes": [
            (0.00, 0.12, 523.25, 0.20, 0.18),  # C5
            (0.09, 0.24, 783.99, 0.22, 0.15),  # G5
        ],
    },
    "success": {
        "description": "Bright three-note major chord arpeggio for successful completion.",
        "notes": [
            (0.00, 0.11, 523.25, 0.20, 0.18),  # C5
            (0.08, 0.11, 659.25, 0.20, 0.18),  # E5
            (0.16, 0.25, 1046.50, 0.22, 0.14),  # C6
        ],
    },
    "error": {
        "description": "Low descending two-tone cue for errors or blocked steps.",
        "notes": [
            (0.00, 0.16, 440.00, 0.25, 0.30),  # A4
            (0.15, 0.26, 311.13, 0.27, 0.30),  # Eb4
        ],
    },
    "alert": {
        "description": "Crisp double-pulse alert tone for urgent events.",
        "notes": [
            (0.00, 0.11, 880.00, 0.28, 0.25),  # A5
            (0.14, 0.11, 880.00, 0.28, 0.25),  # A5
            (0.28, 0.22, 1174.66, 0.26, 0.20),  # D6
        ],
    },
    "warning": {
        "description": "Moderate two-tone caution chime.",
        "notes": [
            (0.00, 0.15, 554.37, 0.24, 0.25),  # C#5
            (0.14, 0.20, 466.16, 0.24, 0.25),  # Bb4
        ],
    },
    "ping": {
        "description": "Subtle single Zen bell ping before short updates.",
        "notes": [
            (0.00, 0.22, 740.00, 0.20, 0.18),  # F#5
        ],
    },
    "progress": {
        "description": "Soft low-profile tick for background progress milestones.",
        "notes": [
            (0.00, 0.10, 622.25, 0.16, 0.12),  # Eb5
        ],
    },
}

EVENT_DEFAULT_CHIME: dict[str, str] = {
    "attention": "attention",
    "question": "question",
    "done": "done",
    "success": "success",
    "error": "error",
    "alert": "alert",
    "warning": "warning",
    "progress": "progress",
    "reminder": "attention",
    "info": "ping",
}


def list_chimes() -> list[dict[str, str]]:
    return [
        {"name": name, "description": spec["description"]}
        for name, spec in CHIME_PATTERNS.items()
    ]


def synthesize_chime(name: str, sample_rate: int = CHIME_SAMPLE_RATE, tail_silence_sec: float = 0.08) -> np.ndarray:
    """Render a soft, click-free float32 mono chime waveform in [-1, 1]."""
    key = (name or "").strip().lower()
    if not key or key == "none":
        return np.zeros(0, dtype=np.float32)
    spec = CHIME_PATTERNS.get(key)
    if spec is None:
        spec = CHIME_PATTERNS["ping"]

    notes = spec["notes"]
    total_sec = max(start + dur for start, dur, _, _, _ in notes) + tail_silence_sec
    total_samples = max(1, int(round(total_sec * sample_rate)))
    buf = np.zeros(total_samples, dtype=np.float32)

    for start_s, dur_s, freq_hz, amp, harm in notes:
        i0 = int(round(start_s * sample_rate))
        n = max(1, int(round(dur_s * sample_rate)))
        i1 = min(total_samples, i0 + n)
        actual_n = i1 - i0
        if actual_n <= 0:
            continue

        t = np.arange(actual_n, dtype=np.float32) / float(sample_rate)
        # Smooth attack + natural exponential bell decay
        attack_samples = max(1, int(0.012 * sample_rate))
        env = np.exp(-t * (5.5 / max(dur_s, 0.08)))
        if actual_n > attack_samples:
            env[:attack_samples] *= np.linspace(0.0, 1.0, attack_samples, dtype=np.float32)
        fade_out = min(actual_n, max(1, int(0.02 * sample_rate)))
        env[-fade_out:] *= np.linspace(1.0, 0.0, fade_out, dtype=np.float32)

        wave = np.sin(2.0 * math.pi * freq_hz * t)
        if harm > 0:
            wave = (1.0 - harm) * wave + harm * np.sin(2.0 * math.pi * (freq_hz * 2.0) * t)
        buf[i0:i1] += (wave * env * amp).astype(np.float32)

    peak = float(np.max(np.abs(buf))) if buf.size else 0.0
    if peak > 0.92:
        buf *= 0.92 / peak
    return buf
