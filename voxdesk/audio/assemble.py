"""Chunk cache IO, streaming assembly into output files, format conversion, peaks."""
from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import numpy as np
import soundfile as sf

from ..paths import slugify, unique_path

FORMATS = {"wav": "WAV 16-bit", "flac": "FLAC (lossless)", "mp3": "MP3 192 kbit/s", "ogg": "Ogg Opus 64 kbit/s"}


def has_ffmpeg() -> bool:
    return shutil.which("ffmpeg") is not None


# ----------------------------------------------------------------------------- chunk cache

def cache_path(cache_dir: Path, key: str) -> Path:
    return Path(cache_dir) / key[:2] / f"{key}.wav"


def trim_and_fade(a: np.ndarray, sr: int, thresh_db: float = -45.0, keep_ms: int = 40) -> np.ndarray:
    a = np.nan_to_num(np.asarray(a, dtype=np.float32).reshape(-1))
    if a.size == 0:
        return a
    thr = 10 ** (thresh_db / 20)
    idx = np.flatnonzero(np.abs(a) > thr)
    if idx.size:
        keep = int(sr * keep_ms / 1000)
        a = a[max(0, idx[0] - keep): min(a.size, idx[-1] + keep)]
    f = min(a.size // 2, int(sr * 0.005))
    if f > 0:
        ramp = np.linspace(0, 1, f, dtype=np.float32)
        a[:f] *= ramp
        a[-f:] *= ramp[::-1]
    peak = float(np.max(np.abs(a))) if a.size else 0.0
    if peak > 0.99:
        a = a * (0.99 / peak)
    return a


def write_chunk(path: Path, audio: np.ndarray, sr: int) -> float:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".part")
    sf.write(tmp, audio, sr, subtype="PCM_16", format="WAV")
    os.replace(tmp, path)
    return audio.size / sr


def _resample(a: np.ndarray, sr_in: int, sr_out: int) -> np.ndarray:
    if sr_in == sr_out or a.size == 0:
        return a
    n = int(round(a.size * sr_out / sr_in))
    return np.interp(np.linspace(0, a.size - 1, n), np.arange(a.size), a).astype(np.float32)


# ----------------------------------------------------------------------------- assembly

def group_chunks(chunks: list[dict], sections: list[dict], split_level: int) -> list[tuple[str, list[dict]]]:
    """Group chunks into output files. split_level 0 = everything in one file."""
    if not split_level:
        return [("", chunks)]
    secs = {s["index"]: s for s in sections}
    groups: list[tuple[str, list[dict]]] = []
    last_sec = None
    for c in chunks:
        s = secs.get(c["section"], {})
        starts = (c["section"] != last_sec and 1 <= s.get("level", 0) <= split_level and not s.get("cont"))
        if starts or not groups:
            groups.append((s.get("title", ""), []))
        groups[-1][1].append(c)
        last_sec = c["section"]
    return groups


def _srt_time(t: float) -> str:
    ms = int(round(t * 1000))
    h, ms = divmod(ms, 3600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def assemble(chunks: list[dict], sections: list[dict], cache_dir: Path, keys: list[str],
             out_dir: Path, base: str, fmt: str = "wav", split_level: int = 0,
             subtitles: bool = False, should_cancel=lambda: False) -> list[dict]:
    """Stream cached chunk WAVs (+ silences) into one or more output files."""
    out_dir.mkdir(parents=True, exist_ok=True)
    key_of = {c["idx"]: k for c, k in zip(chunks, keys)}
    groups = group_chunks(chunks, sections, split_level)
    results = []
    if fmt in ("mp3", "ogg") and not has_ffmpeg():
        fmt = "wav"
    for gi, (title, group) in enumerate(groups, 1):
        if not group:
            continue
        stem = base if len(groups) == 1 else f"{base}_{gi:02d}_{slugify(title, 32)}"
        final = unique_path(out_dir / f"{stem}.{fmt}")
        direct = fmt in ("wav", "flac")
        target = final if direct else final.with_suffix(".tmp.wav")
        sr = None
        t = 0.0
        srt: list[str] = []
        fh = None
        try:
            for c in group:
                if should_cancel():
                    raise InterruptedError
                a, csr = sf.read(cache_path(cache_dir, key_of[c["idx"]]), dtype="float32")
                if fh is None:
                    sr = csr
                    fh = sf.SoundFile(target, "w", sr, 1, subtype="PCM_16",
                                      format="FLAC" if fmt == "flac" else "WAV")
                a = _resample(a.reshape(-1), csr, sr)
                fh.write(a)
                start, t = t, t + a.size / sr
                if subtitles:
                    srt.append(f"{len(srt) + 1}\n{_srt_time(start)} --> {_srt_time(t)}\n{c['text']}\n")
                pause = int(c.get("pause_after_ms", 0))
                if pause > 0 and c is not group[-1]:
                    fh.write(np.zeros(int(sr * pause / 1000), np.float32))
                    t += pause / 1000
        except BaseException:
            if fh is not None:
                fh.close()
            target.unlink(missing_ok=True)
            raise
        if fh is not None:
            fh.close()
        if not direct:
            _ffmpeg_convert(target, final, fmt)
            target.unlink(missing_ok=True)
        if subtitles:
            final.with_suffix(".srt").write_text("\n".join(srt), "utf-8")
        results.append({"path": str(final), "dur": round(t, 2), "title": title})
    return results


def _ffmpeg_convert(src: Path, dst: Path, fmt: str) -> None:
    args = {"mp3": ["-c:a", "libmp3lame", "-b:a", "192k"],
            "ogg": ["-c:a", "libopus", "-b:a", "64k"]}[fmt]
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(src), *args, str(dst)],
                   check=True, stdin=subprocess.DEVNULL)


# ----------------------------------------------------------------------------- waveform

def compute_peaks(path: str | Path, n: int = 600) -> np.ndarray:
    """Max-abs peaks in n buckets; reads in blocks so multi-hour files stay cheap on RAM."""
    path = Path(path)
    try:
        info = sf.info(str(path))
    except Exception:
        return _peaks_via_ffmpeg(path, n)
    frames = info.frames
    if frames <= 0:
        return np.zeros(n, np.float32)
    bucket = max(1, frames // n)
    peaks = np.zeros(n, np.float32)
    i = 0
    for block in sf.blocks(str(path), blocksize=bucket * 64, dtype="float32", always_2d=True):
        mono = np.abs(block).max(axis=1)
        for j in range(0, mono.size, bucket):
            if i >= n:
                break
            peaks[i] = mono[j:j + bucket].max(initial=0)
            i += 1
    m = peaks.max()
    return peaks / m if m > 0 else peaks


def _peaks_via_ffmpeg(path: Path, n: int) -> np.ndarray:
    if not has_ffmpeg():
        return np.zeros(n, np.float32)
    try:
        raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(path), "-ac", "1", "-ar", "4000",
                              "-f", "f32le", "-"], capture_output=True, check=True).stdout
    except Exception:
        return np.zeros(n, np.float32)
    a = np.abs(np.frombuffer(raw, np.float32))
    if a.size == 0:
        return np.zeros(n, np.float32)
    pad = (-a.size) % n
    a = np.pad(a, (0, pad)).reshape(n, -1).max(axis=1)
    m = a.max()
    return a / m if m > 0 else a
