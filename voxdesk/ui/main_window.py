"""Main window and controller: wires sidebar, chat view, inspector, player and worker."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QAction, QKeySequence, QShortcut
from PySide6.QtWidgets import (QLabel, QMainWindow, QMessageBox, QSplitter, QVBoxLayout, QWidget)

from .. import __version__
from ..engines import ENGINES
from ..jobs import build_payload, sections_for
from ..paths import save_settings
from ..store.chatlog import ChatLog
from ..store.project import Project, Workspace
from ..text.chunker import build_chunks
from ..text.parse import detect_format
from .chat_view import ChatView
from .dialogs import PiperVoicesDialog, SettingsDialog, TextViewer
from .icons import icon
from .inspector import Inspector
from .player import PlayerBar
from .sections_dialog import SectionsDialog
from .sidebar import Sidebar
from .voice_dialog import VoiceCloneDialog
from .worker_client import WorkerClient

HELP = """<h3>Writing text for Voxdesk</h3>
<p>Plain text and Markdown are both supported, from a sentence to a whole book. Markdown
formatting is removed before speaking; headings become sections (with a pause), lists are read
item by item, code blocks and tables are skipped unless enabled in the right panel. Links are
read as their text, images as their alt text.</p>
<h4>Changing tone, voice or speed for a section</h4>
<p>Put a directive on its own line. In Markdown use an HTML comment (invisible when rendered); in
plain text use double brackets:</p>
<pre>
&lt;!-- tts: tone=calm --&gt;
## Chapter 3                ← the whole chapter is calm

[[tts: voice=bm_george speed=0.9]]   ← from here to the next heading
[[tts: pause=2s]]           ← insert a 2 second pause
[[tts: skip]]               ← don't read this section
[[tts: reset]]              ← back to the panel settings
[[tts: global tone=warm]]   ← whole document
</pre>
<p>Tones: neutral, calm, warm, serious, excited, dramatic, urgent, soft. With Kokoro and Piper a
tone changes pacing (speed and pauses); with Chatterbox it also changes the delivery.</p>
<p>Or skip the syntax: click <b>Sections &amp; tone…</b> to set voice, tone, speed or skip per
section in a table.</p>
<h4>Plain text chapters</h4>
<p>Lines like “Chapter 4”, “Kapittel 2”, “Prologue” or Roman numerals on their own line start a
new section (can be switched off).</p>
<h4>Code in the text</h4>
<p>Code-like words are read smoothly: <code>std::option&lt;test&gt;</code> is spoken as
“std option of test”, <code>ptr-&gt;next</code> as “ptr next”.</p>
<h4>Your own voice</h4>
<p><b>File ▸ Add my voice…</b> (or the microphone button next to Voice when Chatterbox is selected):
upload a recording or record 10–20 s of clear speech. It becomes a Chatterbox voice.</p>
<h4>Editing</h4>
<p>Click <b>Edit</b> on a text in the chat (or double-click it) to change it; Ctrl+S saves,
Ctrl+Enter saves and generates a new take.</p>
<h4>Shortcuts</h4>
<p>Ctrl+Enter generate · Ctrl+Shift+Enter sections &amp; tone · Ctrl+P preview · Ctrl+N new chat ·
Ctrl+K filter chats · Space (when not typing) or Ctrl+Space play/pause · Ctrl+←/→ skip 5 s</p>
"""


class MainWindow(QMainWindow):
    def __init__(self, settings: dict):
        super().__init__()
        self.settings = settings
        self.setWindowTitle("Voxdesk")
        self.resize(1360, 860)
        self.ws = Workspace(Path(settings["workspace"]))
        self.project: Project | None = None
        self.log: ChatLog | None = None
        self.jobs: dict[str, dict] = {}      # job_id -> {project, chat_dir, label, state, text_id}
        self.device_info = ""

        self.worker = WorkerClient(settings, self)
        self.sidebar = Sidebar(self.ws)
        self.chat = ChatView(self)
        self.inspector = Inspector(settings)
        self.player = PlayerBar()

        split = QSplitter(Qt.Horizontal)
        split.addWidget(self.sidebar)
        split.addWidget(self.chat)
        split.addWidget(self.inspector)
        split.setStretchFactor(1, 1)
        split.setSizes([260, 800, 290])
        split.setChildrenCollapsible(False)
        self.sidebar.setMinimumWidth(200)
        self.inspector.setMinimumWidth(250)
        central = QWidget()
        cl = QVBoxLayout(central)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.setSpacing(0)
        cl.addWidget(split, 1)
        cl.addWidget(self.player)
        self.setCentralWidget(central)

        self.device_label = QLabel("Starting synthesis process…")
        self.device_label.setProperty("role", "ok")
        self.statusBar().addPermanentWidget(self.device_label)
        self._menus()

        # wiring
        self.sidebar.chat_selected.connect(self.open_chat)
        self.sidebar.chat_removed.connect(self._chat_removed)
        self.sidebar.project_changed.connect(lambda root: self.inspector.refresh_outputs()
                                             if self.project and str(self.project.root) == root else None)
        self.inspector.changed.connect(self.chat.composer.set_chips)
        self.inspector.cancel_job.connect(self.cancel_job)
        self.inspector.piper_voices_requested.connect(self._piper_voices)
        self.inspector.clone_voice_requested.connect(self.add_my_voice)
        self.player.playing_changed.connect(self.chat.set_playing)
        self.player.install_shortcuts(self)
        w = self.worker
        w.ready.connect(self._ready)
        w.status.connect(self._worker_status)
        w.progress.connect(self._progress)
        w.finished.connect(self._finished)
        w.cancelled.connect(self._cancelled)
        w.failed.connect(self._failed)
        w.preview_ready.connect(lambda p: self.player.play_files([p]))
        w.preview_failed.connect(lambda m: self._error("Preview failed", m))

        QShortcut(QKeySequence("Ctrl+N"), self, activated=self.sidebar.new_chat)
        QShortcut(QKeySequence("Ctrl+K"), self, activated=lambda: (self.sidebar.search.setFocus(),
                                                                  self.sidebar.search.selectAll()))
        self._restore_last()

    # ================================================================== menus
    def _menus(self):
        mb = self.menuBar()
        f = mb.addMenu("&File")
        f.addAction("New project…", self.sidebar.new_project)
        a = QAction("New chat…", self, triggered=lambda: self.sidebar.new_chat())
        f.addAction(a)
        f.addAction("Attach text file…", lambda: self.chat.composer.pick_files() if self.log else None)
        f.addSeparator()
        f.addAction(icon("mic"), "Add my voice…", self.add_my_voice)
        f.addAction("Settings…", self._settings_dialog, QKeySequence("Ctrl+,"))
        f.addAction("Unload model (free memory)", self.worker.unload)
        f.addSeparator()
        f.addAction("Quit", self.close, QKeySequence("Ctrl+Q"))
        h = mb.addMenu("&Help")
        h.addAction("Text, Markdown and tone directives", self._help, QKeySequence("F1"))
        h.addAction("About Voxdesk", lambda: QMessageBox.about(
            self, "About Voxdesk",
            f"<b>Voxdesk {__version__}</b><br>Local, free text-to-speech studio.<br><br>"
            + "<br>".join(f"{c.name}: {c.license}" for c in ENGINES.values())))

    def _help(self):
        box = QMessageBox(self)
        box.setWindowTitle("Text, Markdown and tone directives")
        box.setTextFormat(Qt.RichText)
        box.setText(HELP)
        box.exec()

    # ================================================================== chat selection
    def _restore_last(self):
        last = self.settings.get("last_chat")
        if last and Path(last, ChatLog.FILE).exists():
            root = Path(last).parent.parent
            self.open_chat(str(root), last)
            self.sidebar.select_chat(last)
        else:
            self.inspector.set_project(self.ws.scratch)
            self.project = self.ws.scratch
            self.chat.composer.set_chips(self.inspector.values())

    def open_chat(self, root: str, chat_dir: str) -> None:
        root_p = Path(root)
        if self.project is None or self.project.root != root_p:
            self.project = self.ws.scratch if root_p == self.ws.scratch.root else Project(root_p)
            self.inspector.set_project(self.project)
        self.log = ChatLog(Path(chat_dir)).load()
        self.chat.set_chat(self.project, self.log)
        self.chat.composer.set_chips(self.inspector.values())
        self.settings["last_chat"] = chat_dir
        save_settings(self.settings)
        self.chat.composer.edit.setFocus()

    def _chat_removed(self, chat_dir: str):
        if self.log and str(self.log.dir) == chat_dir:
            self.log = None
            self.chat.set_chat(None, None)

    # ================================================================== controller API (used by ChatView)
    def current_settings(self) -> dict:
        return self.inspector.values()

    def status(self, msg: str, ms: int = 5000) -> None:
        self.statusBar().showMessage(msg, ms)

    def is_active(self, job_id: str) -> bool:
        return job_id in self.worker.active

    def player_path(self) -> str:
        return self.player.current_path()

    def player_playing(self) -> bool:
        return self.player.is_playing()

    def toggle_player(self) -> None:
        self.player.toggle()

    def play(self, paths: list[str], idx: int = 0, frac: float | None = None) -> None:
        if self.player.current_path() != paths[idx] or self.player.playlist != paths:
            self.player.play_files(paths, idx)
        if frac is not None:
            QTimer.singleShot(150, lambda: self.player._seek_frac(frac))
            if not self.player.is_playing():
                self.player.toggle()

    def view_text(self, log: ChatLog, item: dict, edit: bool = False) -> None:
        """Show a chat text (rendered Markdown) with an Edit tab; save edits back into the chat."""
        name = Path(item.get("source", "")).name or "Text"
        old = log.read_text(item)
        dlg = TextViewer(name, old, self, fmt=item.get("format", "plain"), edit=edit)
        if not dlg.exec():
            return
        if dlg.saved:
            extra = {}
            if item.get("overrides"):
                # per-section settings are stored by section index: keep them only if the
                # section structure (titles) is unchanged, otherwise they'd hit the wrong sections
                gen = self.current_settings()
                before = [s.title for s in sections_for(old, item.get("format", "plain"), gen)]
                after = [s.title for s in sections_for(dlg.text, dlg.fmt, gen)]
                if before != after:
                    extra["overrides"] = {}
                    self.status("Sections changed – per-section tone settings were reset.", 8000)
            item = log.update_text(item["id"], dlg.text, dlg.fmt, **extra)
            if log is self.log:
                self.chat.rebuild(keep_scroll=True)
            if not dlg.generate:
                self.status("Text saved. Use “Generate again” for a new take.")
        if dlg.generate:
            self.generate_text(item, ask_sections=False)

    def _composer_inputs(self) -> list[tuple[str, str, str | None]]:
        """[(text, fmt, source)] from attachments and the edit box."""
        comp = self.chat.composer
        choice = comp.fmt.currentData()
        out = []
        for path, content in comp.attachments:
            fmt = detect_format(content, path) if choice == "auto" else choice
            out.append((content, fmt, Path(path).name))
        typed = comp.edit.toPlainText()
        if typed.strip():
            fmt = detect_format(typed) if choice == "auto" else choice
            out.append((typed, fmt, None))
        return out

    def generate_from_composer(self, ask_sections: bool) -> None:
        if not self.log:
            return
        inputs = self._composer_inputs()
        if not inputs:
            self.status("Type some text or attach a file first.")
            return
        items = [self.log.add_text(text, fmt, src) for text, fmt, src in inputs]
        self.chat.composer.clear()
        self.chat.rebuild()
        for it in items:
            if not self.generate_text(it, ask_sections=ask_sections):
                break

    def generate_text(self, item: dict, ask_sections: bool) -> bool:
        if not self.log or not self.project:
            return False
        gen = self.current_settings()
        cls = ENGINES.get(gen["engine"])
        ok, hint = cls.is_available()
        if not ok:
            self._error("Engine not installed", f"{cls.name} is not installed.\n\nInstall it with:\n  {hint}\n\n"
                        "or choose another engine in the right panel.")
            return False
        if not gen.get("voice"):
            self._error("No voice", f"{cls.name} has no voices yet. "
                        + ("Use the + button next to Voice to download one." if gen["engine"] == "piper" else ""))
            return False
        text = self.log.read_text(item)
        sections = sections_for(text, item.get("format", "plain"), gen)
        overrides = dict(item.get("overrides") or {})
        if ask_sections:
            dlg = SectionsDialog(sections, gen, self.inspector.voices(), overrides,
                                 Path(item.get("source", "")).name or self.log.title, self)
            if not dlg.exec():
                return False
            overrides = dlg.overrides()
            self.log.edit(item["id"], overrides=overrides)
            if not dlg.generate:
                self.status("Section settings saved.")
                return True
        chunks = build_chunks(sections, gen, overrides, self.project.pronunciation())
        if not chunks:
            self._error("Nothing to read", "After removing formatting and skipped sections, no text is left.")
            return False
        job = self.log.add_job(item["id"], gen, overrides, len(chunks))
        self._submit(self.project, self.log, item, job)
        return True

    def resume_job(self, log: ChatLog, job_id: str) -> None:
        job = log.items.get(job_id)
        item = log.items.get(job.get("of")) if job else None
        if not job or not item:
            self._error("Cannot resume", "The text for this job was removed.")
            return
        self._submit(self.project, log, item, job)

    def _submit(self, project: Project, log: ChatLog, item: dict, job: dict) -> None:
        payload = build_payload(project, log, item, job, self.settings)
        label = (Path(item.get("source", "")).stem or log.title)[:28]
        self.jobs[job["id"]] = {"project": project, "chat_dir": str(log.dir), "label": label,
                                "state": "queued", "text_id": item["id"], "settings": job["settings"]}
        log.set_job_state(job["id"], "queued", done=0)
        self.worker.submit(payload)
        self._refresh_queue()
        if self.log and self.log.dir == log.dir:
            self.chat.rebuild()

    def cancel_job(self, job_id: str) -> None:
        self.worker.cancel(job_id)
        self.status("Cancelling…")

    def preview_composer(self) -> None:
        inputs = self._composer_inputs()
        if not inputs:
            self.status("Nothing to preview.")
            return
        text, fmt, _ = inputs[0]
        gen = self.current_settings()
        ok, hint = ENGINES[gen["engine"]].is_available()
        if not ok:
            self._error("Engine not installed", f"Install with: {hint}")
            return
        sections = sections_for(text[:20000], fmt, gen)
        chunks = build_chunks(sections, gen, {}, self.project.pronunciation() if self.project else [])
        if not chunks:
            return
        c = chunks[0]
        sample = c.text
        for nxt in chunks[1:]:
            if len(sample) > 220 or nxt.voice != c.voice:
                break
            sample += " " + nxt.text
        self.status("Generating preview…")
        self.worker.preview(engine=gen["engine"], text=sample, voice=c.voice, speed=c.speed,
                            expressiveness=c.expressiveness, cfg=c.cfg)

    # ================================================================== worker events
    def _ready(self, device: str, info: str):
        self.device_info = info
        self.device_label.setText(f"●  {info}")

    def _worker_status(self, text: str):
        self.status(text, 8000)
        self.device_label.setText(f"●  {self.device_info}  ·  {text}")

    def _job_log(self, job_id: str) -> ChatLog | None:
        j = self.jobs.get(job_id)
        if not j:
            return None
        if self.log and str(self.log.dir) == j["chat_dir"]:
            return self.log
        p = Path(j["chat_dir"])
        return ChatLog(p).load() if (p / ChatLog.FILE).exists() else None

    def _progress(self, job_id, done, total, rtf, eta):
        j = self.jobs.get(job_id)
        if not j:
            return
        if j["state"] != "running":
            j["state"] = "running"
            log = self._job_log(job_id)
            if log:
                log.set_job_state(job_id, "running")
            self._refresh_queue()
        j["done"], j["total"] = done, total
        if self.log and str(self.log.dir) == j["chat_dir"] and job_id in self.log.items:
            self.log.items[job_id].update(done=done, total=total, state="running")
            if done == total:
                self.log.items[job_id]["state"] = "assembling"
            self.chat.update_job(job_id, rtf, eta)

    def _finished(self, job_id, files):
        j = self.jobs.get(job_id)
        log = self._job_log(job_id)
        if j and log:
            log.set_job_state(job_id, "done", done=j.get("total", 0))
            log.add_audio(j["text_id"], job_id, files, j["settings"])
            j["state"] = "done"
        total = sum(f.get("dur", 0) for f in files)
        self.device_label.setText(f"●  {self.device_info}")
        self.status(f"Finished: {len(files)} file(s), {total / 60:.1f} min of audio", 10000)
        self._refresh_queue()
        if log is self.log and self.log:
            self.chat.rebuild()

    def _cancelled(self, job_id):
        j = self.jobs.get(job_id)
        log = self._job_log(job_id)
        if j:
            j["state"] = "cancelled"
            if log:
                log.set_job_state(job_id, "cancelled", done=j.get("done", 0))
        self.status("Cancelled. Click Resume to continue later – finished chunks are kept.")
        self._refresh_queue()
        if log is self.log and self.log:
            self.chat.rebuild(keep_scroll=True)

    def _failed(self, job_id, message, detail):
        j = self.jobs.get(job_id)
        log = self._job_log(job_id)
        if j:
            j["state"] = "error"
            if log:
                log.set_job_state(job_id, "error", done=j.get("done", 0), error=message)
        self._refresh_queue()
        if log is self.log and self.log:
            self.chat.rebuild(keep_scroll=True)
        if detail:
            print(detail)
        self.status(f"Error: {message}", 15000)

    def _refresh_queue(self):
        rows = [(jid, j["label"], j["state"]) for jid, j in self.jobs.items()]
        active = [r for r in rows if r[2] in ("running", "queued")]
        recent = [r for r in rows if r[2] not in ("running", "queued")][-5:]
        self.inspector.set_queue(active + recent[::-1])

    # ================================================================== misc
    def _error(self, title: str, msg: str):
        QMessageBox.warning(self, title, msg)

    def add_my_voice(self):
        """Upload/record a clip of the user's voice; select it with Chatterbox."""
        dlg = VoiceCloneDialog(self.settings, self)
        if not dlg.exec() or not dlg.voice_id:
            return
        name = Path(dlg.voice_id).stem
        if self.inspector.use_engine("chatterbox"):
            self.inspector.refresh_voices(select=dlg.voice_id)
            self.status(f"Voice “{name}” added and selected (Chatterbox). Generate to hear it.", 10000)
        else:
            hint = ENGINES["chatterbox"].is_available()[1]
            QMessageBox.information(self, "Voice saved",
                                    f"“{name}” was saved. To speak with it, install the Chatterbox engine:\n\n"
                                    f"  {hint}\n\nthen restart Voxdesk and pick Chatterbox → {name}.")

    def _piper_voices(self):
        PiperVoicesDialog(self.settings["piper_voice_dir"], self).exec()
        self.inspector.refresh_voices()

    def _settings_dialog(self):
        dlg = SettingsDialog(self.settings, self.device_info, self)
        if not dlg.exec():
            return
        old = dict(self.settings)
        self.settings.update(dlg.values())
        save_settings(self.settings)
        self.inspector.app_settings = self.settings
        self.inspector.refresh_voices()
        if old["workspace"] != self.settings["workspace"]:
            self.ws = Workspace(Path(self.settings["workspace"]))
            self.sidebar.ws = self.ws
            self.log = None
            self.chat.set_chat(None, None)
            self.sidebar.refresh()
        if old["device"] != self.settings["device"]:
            self.device_label.setText("Restarting synthesis process…")
            self.worker.restart(self.settings)
        else:
            self.worker.update_settings(self.settings)

    def closeEvent(self, e):
        if self.worker.active:
            r = QMessageBox.question(self, "Jobs still running",
                                     f"{len(self.worker.active)} job(s) are running. Quit anyway?\n"
                                     "You can resume them later; finished chunks are kept.")
            if r != QMessageBox.Yes:
                e.ignore()
                return
            for jid in list(self.worker.active):
                log = self._job_log(jid)
                if log:
                    log.set_job_state(jid, "cancelled", done=self.jobs.get(jid, {}).get("done", 0))
        self.player.stop()
        self.worker.stop()
        e.accept()

