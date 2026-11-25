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
