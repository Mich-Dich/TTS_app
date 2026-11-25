import soundfile as sf

from voxdesk.engines.fake import FakeEngine
from voxdesk.jobs import build_payload
from voxdesk.store.project import Workspace
from voxdesk.worker.process import run_job

DOC = "# Book\n\n" + "\n\n".join(
    f"## Chapter {i}\n\n" + " ".join(f"Sentence {j} of chapter {i} is here." for j in range(30)) for i in range(1, 5))


def _setup(tmp_path, **gen):
    ws = Workspace(tmp_path / "ws")
    p = ws.create_project("Test")
    p.set_defaults(dict(p.defaults, engine="fake", voice="low", **gen))
    log = p.create_chat("c")
    t = log.add_text(DOC, "markdown", "book.md")
    job = log.add_job(t["id"], p.defaults, {}, 0)
    return p, log, t, job


def _run(payload, cancel_after=None):
    events, eng = [], FakeEngine("cpu", {})
    synth_calls = {"n": 0}
    orig = eng.synth

    def counting(*a, **k):
        synth_calls["n"] += 1
        return orig(*a, **k)
    eng.synth = counting

    def should_cancel(_):
        return cancel_after is not None and synth_calls["n"] >= cancel_after
    run_job(payload, lambda _id: eng, events.append, should_cancel)
    return events, synth_calls["n"]


def test_split_output_and_srt(tmp_path):
    p, log, t, job = _setup(tmp_path, split_level=2, subtitles=True, format="flac")
    payload = build_payload(p, log, t, job, {})
    events, n = _run(payload)
    done = [e for e in events if e["ev"] == "done"][0]
    names = [f["title"] for f in done["files"]]
    assert names == ["Book", "Chapter 1", "Chapter 2", "Chapter 3", "Chapter 4"]
    for f in done["files"]:
        info = sf.info(f["path"])
        assert info.format == "FLAC" and abs(info.duration - f["dur"]) < 0.05
        assert f["path"].replace(".flac", ".srt")
    assert n == len(payload["chunks"])


def test_cancel_then_resume_uses_cache(tmp_path):
    p, log, t, job = _setup(tmp_path)
    payload = build_payload(p, log, t, job, {})
    events, n1 = _run(payload, cancel_after=5)
    assert events[-1]["ev"] == "cancelled" and n1 == 5
    events, n2 = _run(payload)
    assert events[-1]["ev"] == "done"
    assert n2 == len(payload["chunks"]) - 5          # first 5 came from the cache
    events, n3 = _run(payload)
    assert n3 == 0                                     # fully cached: instant re-assembly
    assert len(list((p.root / "output" / "drafts").glob("book*.wav"))) == 2   # takes never overwrite
