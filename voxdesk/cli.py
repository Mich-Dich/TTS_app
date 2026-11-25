"""Headless use: voxdesk-cli book.md -o out/ --engine kokoro --voice af_heart

Runs the same parser, chunker, cache and assembly as the GUI, in-process.
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

from .engines import ENGINES, detect_device, get_engine_class
from .paths import load_settings, slugify
from .store.project import DEFAULT_GEN
from .text.chunker import build_chunks, estimate_seconds
from .text.parse import detect_format
from .jobs import sections_for
from .worker.process import run_job


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="voxdesk-cli", description=__doc__)
    ap.add_argument("input", help=".txt or .md file ('-' for stdin)")
    ap.add_argument("-o", "--out-dir", default=".")
    ap.add_argument("--engine", default="kokoro", choices=list(ENGINES))
    ap.add_argument("--voice", default=None)
    ap.add_argument("--speed", type=float, default=1.0)
    ap.add_argument("--tone", default="neutral")
    ap.add_argument("--format", default="wav", choices=["wav", "flac", "mp3", "ogg"])
    ap.add_argument("--split", type=int, default=0, help="one file per heading level N (0 = single file)")
    ap.add_argument("--srt", action="store_true", help="also write subtitles")
    ap.add_argument("--plain", action="store_true", help="treat input as plain text")
    ap.add_argument("--markdown", action="store_true", help="treat input as markdown")
    ap.add_argument("--cache-dir", default=None)
    ap.add_argument("--device", default=None, choices=["auto", "cpu", "cuda"])
    ap.add_argument("--sections", action="store_true", help="only list sections and exit")
    a = ap.parse_args(argv)

    text = sys.stdin.read() if a.input == "-" else Path(a.input).read_text("utf-8", errors="replace")
    fmt = "plain" if a.plain else "markdown" if a.markdown else detect_format(text, a.input)
    settings = load_settings()
    if a.device:
        settings["device"] = a.device
    cls = get_engine_class(a.engine)
    voice = a.voice or (cls.list_voices(settings)[0].id if cls.list_voices(settings) else "default")
    gen = dict(DEFAULT_GEN, engine=a.engine, voice=voice, speed=a.speed, tone=a.tone)
    sections = sections_for(text, fmt, gen)
    chunks = build_chunks(sections, gen)
    words = sum(s.words for s in sections)
    print(f"{fmt}: {len(sections)} sections, {words} words, {len(chunks)} chunks, "
          f"≈{estimate_seconds(words, a.speed) / 60:.1f} min of audio", file=sys.stderr)
    if a.sections:
        for s in sections:
            d = " ".join(f"{k}={v}" for k, v in s.directives.items())
            print(f"{s.index:4d} {'#' * s.level or '·':6s} {s.title[:60]:60s} {s.words:6d} words  {d}")
        return 0

    device, info = detect_device(settings.get("device", "auto"))
    print(f"Device: {info}", file=sys.stderr)
    base = "stdin" if a.input == "-" else slugify(Path(a.input).stem)
    job = {
        "job_id": "cli", "engine": a.engine, "chunks": [c.to_dict() for c in chunks],
        "sections": [{"index": s.index, "title": s.title, "level": s.level, "cont": s.cont} for s in sections],
        "cache_dir": a.cache_dir or str(Path(a.out_dir) / ".voxdesk-cache"),
        "out_dir": a.out_dir, "base": base, "format": a.format, "split_level": a.split, "subtitles": a.srt,
    }
    engines: dict = {}

    def get_engine(eid):
        if eid not in engines:
            print(f"Loading {get_engine_class(eid).name}…", file=sys.stderr)
            engines[eid] = get_engine_class(eid)(device, settings)
        return engines[eid]

    t0 = time.time()

    def emit(ev):
        if ev["ev"] == "progress":
            eta = f" ETA {ev['eta']:.0f}s" if ev.get("eta") else ""
            print(f"\r{ev['done']}/{ev['total']} chunks  {ev['rtf']}× real-time{eta}   ",
                  end="", file=sys.stderr, flush=True)
        elif ev["ev"] == "done":
            print(f"\nDone in {time.time() - t0:.1f}s", file=sys.stderr)
            for f in ev["files"]:
                print(f"{f['path']}\t{f['dur']:.1f}s")
        elif ev["ev"] == "status":
            print(f"\n{ev['text']}", file=sys.stderr)

    run_job(job, get_engine, emit, lambda jid: False)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
