"""Prepare a reference clip of the user's voice for cloning (Chatterbox).

Any common audio file (or a microphone recording) is turned into a clean mono
16-bit WAV in the voice-clip folder: silence trimmed, loudness normalised, capped
in length. Chatterbox then lists it as a voice.
"""
from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path

import numpy as np
import soundfile as sf

from ..paths import slugify, unique_path

IMPORT_EXT = (".wav", ".flac", ".mp3", ".ogg", ".opus", ".m4a", ".aac", ".webm", ".wma", ".mp4")
MIN_SEC, GOOD_MIN, GOOD_MAX, MAX_SEC = 3.0, 8.0, 25.0, 30.0
TARGET_SR = 24000


def load_audio(path: str | Path) -> tuple[np.ndarray, int]:
    """Mono float32 + sample rate. Uses ffmpeg for formats libsndfile can't read (m4a, webm…)."""
    path = Path(path)
    try:
        a, sr = sf.read(str(path), dtype="float32", always_2d=True)
        return a.mean(axis=1), int(sr)
    except Exception as first:
        ff = shutil.which("ffmpeg")
        if not ff:
            raise ValueError(f"Cannot read {path.name} ({first}). Install ffmpeg or use WAV/FLAC/MP3.") from first
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "clip.wav"
            r = subprocess.run([ff, "-v", "error", "-y", "-i", str(path), "-ac", "1", "-ar", str(TARGET_SR), str(out)],
                               capture_output=True, text=True)
            if r.returncode != 0:
                raise ValueError(f"ffmpeg could not read {path.name}: {r.stderr.strip()[:300]}") from first
            a, sr = sf.read(str(out), dtype="float32", always_2d=True)
            return a.mean(axis=1), int(sr)


def resample(a: np.ndarray, sr: int, target: int = TARGET_SR) -> np.ndarray:
    if sr == target or a.size == 0:
        return a
    n = int(round(a.size * target / sr))
    x_old = np.linspace(0.0, 1.0, a.size, endpoint=False)
    x_new = np.linspace(0.0, 1.0, n, endpoint=False)
    return np.interp(x_new, x_old, a).astype(np.float32)


def clean(a: np.ndarray, sr: int, max_sec: float = MAX_SEC) -> np.ndarray:
    """Remove DC, trim leading/trailing silence, cap length, normalise to about -3 dBFS peak."""
    a = np.nan_to_num(np.asarray(a, dtype=np.float32).reshape(-1))
    if a.size == 0:
        return a
    a = a - float(np.mean(a))
    win = max(1, int(sr * 0.02))
    n = a.size // win
    if n:
        rms = np.sqrt(np.mean(a[: n * win].reshape(n, win) ** 2, axis=1))
        thr = max(float(np.max(rms)) * 0.05, 1e-4)        # -26 dB below the loudest 20 ms
        loud = np.flatnonzero(rms > thr)
        if loud.size:
            pad = int(sr * 0.15)
            a = a[max(0, loud[0] * win - pad): min(a.size, (loud[-1] + 1) * win + pad)]
    a = a[: int(sr * max_sec)]
    peak = float(np.max(np.abs(a))) if a.size else 0.0
    if peak > 0:
        a = a * (0.7 / peak)
    f = min(a.size // 2, int(sr * 0.01))
    if f:
        ramp = np.linspace(0, 1, f, dtype=np.float32)
        a[:f] *= ramp
        a[-f:] *= ramp[::-1]
    return a.astype(np.float32)


def check(a: np.ndarray, sr: int, raw: np.ndarray | None = None) -> list[str]:
    """Human-readable warnings about a cleaned clip (`raw`: the input before normalising)."""
    dur = a.size / sr if sr else 0
    out = []
    if dur < MIN_SEC:
        out.append(f"Only {dur:.1f} s of speech – too short. Record at least {GOOD_MIN:.0f} s.")
    elif dur < GOOD_MIN:
        out.append(f"{dur:.1f} s works, but {GOOD_MIN:.0f}–{GOOD_MAX:.0f} s gives a more faithful voice.")
    if raw is not None and raw.size:
        clipped = float(np.mean(np.abs(raw) >= 0.995))
        if clipped > 0.001:
            out.append("The recording seems to clip (too loud). Move a bit away from the microphone.")
    return out


def save_clip(a: np.ndarray, sr: int, ref_dir: str | Path, name: str) -> Path:
    ref = Path(ref_dir).expanduser()
    ref.mkdir(parents=True, exist_ok=True)
    path = unique_path(ref / f"{slugify(name, 40) or 'my-voice'}.wav")
    sf.write(str(path), a, sr, subtype="PCM_16", format="WAV")
    return path


def prepare(source: str | Path | tuple[np.ndarray, int]) -> tuple[np.ndarray, int, list[str]]:
    """File path or (samples, sr) -> cleaned 24 kHz mono samples, sr, warnings."""
    a, sr = load_audio(source) if not isinstance(source, tuple) else source
    raw = np.asarray(a, dtype=np.float32).reshape(-1)
    a = clean(resample(raw, sr), TARGET_SR)
    return a, TARGET_SR, check(a, TARGET_SR, raw)
