from voxdesk.store.chatlog import INLINE_LIMIT, ChatLog
from voxdesk.store.project import Workspace


def test_workspace_and_chat(tmp_path):
    ws = Workspace(tmp_path)
    assert ws.scratch.is_scratch
    p = ws.create_project("Audiobook – Nordlys")
    log = p.create_chat("Ch. 02 The harbour")
    small = log.add_text("Hello there.", "plain")
    big_text = "# Big\n\n" + ("Lorem ipsum dolor sit amet. " * 3000)
    big = log.add_text(big_text, "markdown", "chapter02_full.md")
    assert "text" in small and "text_ref" in big
    assert len(big_text.encode()) > INLINE_LIMIT
    job = log.add_job(big["id"], {"voice": "x"}, {"1": {"tone": "calm"}}, 10)
    log.set_job_state(job["id"], "running", done=3)
    log.add_audio(big["id"], job["id"], [{"path": "output/drafts/a.wav", "dur": 1.0}], {"engine": "fake"})
    log.rename("Harbour")

    again = ChatLog(log.dir).load()
    assert again.title == "Harbour"
    assert again.read_text(again.items[big["id"]]) == big_text
    assert again.items[job["id"]]["state"] == "running" and again.items[job["id"]]["done"] == 3
    refs = p.chats()
    assert refs[0].title == "Harbour"


def test_torn_line_is_ignored(tmp_path):
    log = ChatLog.create(tmp_path / "c", "t")
    log.add_text("ok", "plain")
    with open(log.path, "a") as fh:
        fh.write('{"type":"text","id":"t_broken","te')
    again = ChatLog(log.dir).load()
    assert len(again.items) == 1


def test_compact(tmp_path):
    log = ChatLog.create(tmp_path / "c", "t")
    t = log.add_text("a", "plain")
    for i in range(20):
        log.edit(t["id"], star=bool(i % 2))
    log.compact()
    lines = log.path.read_text().splitlines()
    assert len(lines) == 2
    assert ChatLog(log.dir).load().items[t["id"]]["star"] is True


def test_edit_text_inline_and_sidecar(tmp_path):
    from voxdesk.store.chatlog import INLINE_LIMIT, ChatLog
    log = ChatLog.create(tmp_path / "c", "Chat")
    t = log.add_text("Hello wrld", "plain")
    log.update_text(t["id"], "Hello world", "markdown")
    big = "word " * (INLINE_LIMIT // 4)
    log.update_text(t["id"], big)
    again = ChatLog(tmp_path / "c").load().items[t["id"]]
    assert "text" not in again and again["text_ref"].startswith("texts/")
    assert again["format"] == "markdown" and again["words"] == len(big.split())
    assert log.read_text(again) == big
    log.update_text(t["id"], "short again")
    again = ChatLog(tmp_path / "c").load().items[t["id"]]
    assert again["text"] == "short again" and "text_ref" not in again and "edited" in again


def test_voice_clip_prepare_and_save(tmp_path):
    import numpy as np
    import soundfile as sf
    from voxdesk.audio import voiceclip
    sr = 44100
    t = np.arange(int(sr * 12)) / sr
    speech = 0.3 * np.sin(2 * np.pi * 180 * t) * (np.sin(2 * np.pi * 3 * t) > 0)
    stereo = np.stack([np.r_[np.zeros(sr * 2), speech, np.zeros(sr)]] * 2, axis=1)
    src = tmp_path / "me.flac"
    sf.write(src, stereo, sr)
    a, out_sr, warns = voiceclip.prepare(src)
    assert out_sr == voiceclip.TARGET_SR and 11 < a.size / out_sr < 12.5   # silence trimmed
    assert warns == [] and abs(float(np.max(np.abs(a))) - 0.7) < 0.01
    p1 = voiceclip.save_clip(a, out_sr, tmp_path / "refs", "Dominik")
    p2 = voiceclip.save_clip(a, out_sr, tmp_path / "refs", "Dominik")
    assert p1.name == "dominik.wav" and p2.name == "dominik-2.wav"
    from voxdesk.engines.chatterbox_engine import ChatterboxEngine
    ids = [v.id for v in ChatterboxEngine.list_voices({"chatterbox_ref_dir": str(tmp_path / "refs")})]
    assert "dominik.wav" in ids
    short, _, w = voiceclip.prepare((speech[: sr * 2].astype("float32"), sr))
    assert w and "too short" in w[0]
