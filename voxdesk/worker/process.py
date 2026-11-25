"""Background synthesis process.

Runs in its own OS process so a slow/crashing model or a CUDA OOM never
freezes the window. Talks to the GUI through two multiprocessing queues of
small JSON-able dicts; audio itself goes to disk.

Requests:  synth{job}, cancel{job_id}, preview{engine, text, voice, speed, ...},
           unload, quit
Events:    ready{device, device_info}, status{text}, progress{job_id, done, total, rtf, eta},
           done{job_id, files}, cancelled{job_id}, error{job_id?, message, detail},
           preview{path}
"""
from __future__ import annotations

import queue
import time
import traceback
from collections import deque
from pathlib import Path


def run_job(job: dict, get_engine, emit, should_cancel) -> None:
    from ..audio.assemble import assemble, cache_path, trim_and_fade, write_chunk
    from ..text.chunker import Chunk

    jid = job["job_id"]
    chunks = job["chunks"]
    total = len(chunks)
    cache = Path(job["cache_dir"])
    engine = None
    keys: list[str] = []
    done = 0
    synth_time, audio_time = 0.0, 0.0
    last_emit = 0.0
    emit({"ev": "progress", "job_id": jid, "done": 0, "total": total, "rtf": 0, "eta": None})
    for c in chunks:
        if should_cancel(jid):
            emit({"ev": "cancelled", "job_id": jid, "done": done, "total": total})
            return
        ch = Chunk(**c)
        engine_id = job["engine"]
        if engine is None:
            engine = get_engine(engine_id)
        key = ch.cache_key(engine.model_id())
        keys.append(key)
        p = cache_path(cache, key)
        if not p.exists():
            t0 = time.perf_counter()
            audio = engine.synth(ch.text, ch.voice, ch.speed, ch.expressiveness, ch.cfg)
            audio = trim_and_fade(audio, engine.sample_rate)
            dur = write_chunk(p, audio, engine.sample_rate)
            synth_time += time.perf_counter() - t0
            audio_time += dur
        done += 1
        now = time.perf_counter()
        if now - last_emit > 0.2 or done == total:
            last_emit = now
            rtf = audio_time / synth_time if synth_time > 0 else 0
            remaining_chars = sum(len(x["text"]) for x in chunks[done:])
            done_chars = max(1, sum(len(x["text"]) for x in chunks[:done]))
            eta = synth_time / done_chars * remaining_chars if synth_time > 0 else None
            emit({"ev": "progress", "job_id": jid, "done": done, "total": total,
                  "rtf": round(rtf, 2), "eta": eta})
    emit({"ev": "status", "text": "Assembling audio…", "job_id": jid})
    try:
        files = assemble(chunks, job["sections"], cache, keys, Path(job["out_dir"]), job["base"],
                         job["format"], job["split_level"], job["subtitles"],
                         should_cancel=lambda: should_cancel(jid))
    except InterruptedError:
        emit({"ev": "cancelled", "job_id": jid, "done": done, "total": total})
        return
    emit({"ev": "done", "job_id": jid, "files": files})


def worker_main(req_q, ev_q, app_settings: dict) -> None:
    from ..engines import detect_device, get_engine_class

    def emit(ev):
        ev_q.put(ev)

    device, info = detect_device(app_settings.get("device", "auto"))
    emit({"ev": "ready", "device": device, "device_info": info})

    engines: dict = {}
    pending: deque = deque()
    cancelled: set[str] = set()
    state = {"settings": app_settings}

    def get_engine(engine_id):
        if engine_id not in engines:
            # one model in memory at a time keeps VRAM/RAM predictable
            for e in engines.values():
                e.close()
            engines.clear()
            cls = get_engine_class(engine_id)
            emit({"ev": "status", "text": f"Loading {cls.name} on {device}…"})
            engines[engine_id] = cls(device, state["settings"])
            emit({"ev": "status", "text": f"{cls.name} loaded", "engine": engine_id})
        return engines[engine_id]

    def drain(block: bool):
        try:
            while True:
                msg = req_q.get(timeout=0.25) if block else req_q.get_nowait()
                block = False
                cmd = msg.get("cmd")
                if cmd == "cancel":
                    cancelled.add(msg["job_id"])
                    for m in list(pending):
                        if m.get("job", {}).get("job_id") == msg["job_id"]:
                            pending.remove(m)
                            emit({"ev": "cancelled", "job_id": msg["job_id"]})
                elif cmd == "settings":
                    state["settings"] = msg["settings"]
                elif cmd == "preview":
                    pending.appendleft(msg)  # previews jump the queue
                else:
                    pending.append(msg)
        except queue.Empty:
            pass

    def should_cancel(jid):
        drain(False)
        return jid in cancelled

    while True:
        if not pending:
            drain(True)
            continue
        msg = pending.popleft()
        cmd = msg.get("cmd")
        if cmd == "quit":
            break
        if cmd == "unload":
            for e in engines.values():
                e.close()
            engines.clear()
            emit({"ev": "status", "text": "Model unloaded"})
            continue
        try:
            if cmd == "synth":
                job = msg["job"]
                job_settings = job.get("app_settings")
                if job_settings:
                    state["settings"] = job_settings
                run_job(job, get_engine, emit, should_cancel)
                cancelled.discard(job["job_id"])
            elif cmd == "preview":
                _preview(msg, get_engine, emit)
        except Exception as exc:  # report, keep the worker alive
            jid = msg.get("job", {}).get("job_id")
            emit({"ev": "error", "job_id": jid, "message": f"{type(exc).__name__}: {exc}",
                  "detail": traceback.format_exc(), "preview": cmd == "preview"})


def _preview(msg, get_engine, emit):
    from ..audio.assemble import trim_and_fade, write_chunk
    from ..paths import CACHE_DIR

    eng = get_engine(msg["engine"])
    audio = eng.synth(msg["text"], msg["voice"], msg.get("speed", 1.0),
                      msg.get("expressiveness", 0.5), msg.get("cfg", 0.5))
    audio = trim_and_fade(audio, eng.sample_rate)
    out = CACHE_DIR / "preview" / f"preview-{int(time.time() * 1000)}.wav"
    for old in sorted(out.parent.glob("preview-*.wav"))[:-5] if out.parent.exists() else []:
        old.unlink(missing_ok=True)
    write_chunk(out, audio, eng.sample_rate)
    emit({"ev": "preview", "path": str(out)})
