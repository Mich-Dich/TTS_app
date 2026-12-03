"""Center pane: chat timeline (texts, jobs, audio) and the composer."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QKeySequence, QShortcut
from PySide6.QtWidgets import (QApplication, QComboBox, QFileDialog, QFrame, QHBoxLayout, QLabel,
                               QMenu, QMessageBox, QPlainTextEdit, QProgressBar, QPushButton, QScrollArea,
                               QSizePolicy, QToolButton, QVBoxLayout, QWidget)

from ..store.chatlog import ChatLog
from ..store.project import Project
from ..text.chunker import estimate_seconds
from .icons import icon
from .markdown import snippet, to_html
from .sections_dialog import fmt_dur
from .theme import T
from .waveform import Waveform

TEXT_EXT = (".txt", ".md", ".markdown", ".mdown", ".mkd", ".text")
MAX_ATTACH = 200 * 1024 * 1024


def _ts(item: dict) -> str:
    try:
        return datetime.fromisoformat(item.get("ts", "")).strftime("%d %b %H:%M")
    except ValueError:
        return ""


def _human_bytes(n: int) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024:
            return f"{n:.0f} {unit}"
        n /= 1024
    return f"{n:.1f} TB"


def _lbl(text: str, role: str = "", wrap=False) -> QLabel:
    lb = QLabel(text)
    if role:
        lb.setProperty("role", role)
    lb.setWordWrap(wrap)
    return lb


def _tbtn(name: str, tip: str, color: str | None = None) -> QToolButton:
    b = QToolButton()
    b.setIcon(icon(name, color))
    b.setToolTip(tip)
    b.setCursor(Qt.PointingHandCursor)
    return b


def _gbtn(text: str, name: str | None = None, tip: str = "") -> QPushButton:
    b = QPushButton(icon(name) if name else None, text) if name else QPushButton(text)
    b.setProperty("role", "ghost")
    b.setToolTip(tip)
    b.setCursor(Qt.PointingHandCursor)
    return b


# ============================================================================ cards

class _DblClickLabel(QLabel):
    double_clicked = Signal()

    def mouseDoubleClickEvent(self, e):
        super().mouseDoubleClickEvent(e)
        self.double_clicked.emit()


class TextCard(QFrame):
    def __init__(self, view: "ChatView", item: dict):
        super().__init__()
        self.setObjectName("TextCard")
        self.view, self.item = view, item
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 10, 12, 8)
        lay.setSpacing(6)
        size = item.get("bytes") or len(item.get("text", "").encode())
        bits = ["TEXT", _ts(item), item.get("format", "plain"), f"{item.get('words', 0):,} words", _human_bytes(size)]
        if item.get("source"):
            bits.append(Path(item["source"]).name)
        bits.append(f"≈ {fmt_dur(estimate_seconds(item.get('words', 0)))}")
        lay.addWidget(_lbl("  ·  ".join(b for b in bits if b), "faint"))
        if item.get("edited"):
            bits.append("edited")
        preview, cut = snippet(view.log.preview_text(item, 1400), 700)
        cut = cut or item.get("chars", 0) > 1400
        body = _DblClickLabel(to_html(preview.strip(), item.get("format", "plain"), compact=True)
                      + ("<p style='color:%s'>…</p>" % T["faint"] if cut else ""))
        body.setWordWrap(True)
        body.setTextFormat(Qt.RichText)
        body.setTextInteractionFlags(Qt.TextSelectableByMouse | Qt.LinksAccessibleByMouse)
        body.setOpenExternalLinks(True)
        body.setStyleSheet(f"color:{T['text2']};")
        body.setToolTip("Double-click to edit")
        body.double_clicked.connect(lambda: view.controller.view_text(view.log, item, edit=True))
        lay.addWidget(body)
        row = QHBoxLayout()
        row.setSpacing(2)
        b_view = _gbtn("View full text", "eye")
        b_edit = _gbtn("Edit", "edit", "Edit this text (Ctrl+S saves)")
        b_sec = _gbtn("Sections && tone…", "sliders", "Set voice/tone/speed per section, then generate")
        b_gen = _gbtn("Generate again", "regen", "New take with the current settings")
        b_more = _tbtn("dots", "More")
        for b in (b_view, b_edit, b_sec, b_gen):
            row.addWidget(b)
        row.addStretch()
        row.addWidget(b_more)
        lay.addLayout(row)
        b_view.clicked.connect(lambda: view.controller.view_text(view.log, item))
        b_edit.clicked.connect(lambda: view.controller.view_text(view.log, item, edit=True))
        b_sec.clicked.connect(lambda: view.controller.generate_text(item, ask_sections=True))
        b_gen.clicked.connect(lambda: view.controller.generate_text(item, ask_sections=False))
        b_more.clicked.connect(lambda: self._more(b_more))

    def _more(self, btn):
        m = QMenu(self)
        m.addAction(icon("edit"), "Edit text…", lambda: self.view.controller.view_text(self.view.log, self.item, edit=True))
        if "text" in self.item:
            m.addAction(icon("copy"), "Copy into composer", lambda: self.view.set_composer(self.item["text"]))
        else:
            m.addAction(icon("folder-open"), "Open text file",
                        lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.view.log.dir / self.item["text_ref"]))))
        m.addAction(icon("copy"), "Copy text to clipboard",
                    lambda: QApplication.clipboard().setText(self.view.log.read_text(self.item)))
        m.addSeparator()
        m.addAction(icon("trash"), "Remove from chat", lambda: self.view.remove_item(self.item["id"]))
        m.exec(btn.mapToGlobal(btn.rect().bottomLeft()))


class JobCard(QFrame):
    def __init__(self, view: "ChatView", job: dict):
        super().__init__()
        self.setObjectName("JobCard")
        self.view, self.job = view, job
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(6)
        row = QHBoxLayout()
        self.label = _lbl("", "mono")
        row.addWidget(self.label, 1)
        self.resume_btn = _gbtn("Resume", "play", "Continue. Finished chunks are cached and not redone.")
        self.cancel_btn = _gbtn("Cancel", "stop")
        self.dismiss_btn = _tbtn("x", "Hide this job")
        row.addWidget(self.resume_btn)
        row.addWidget(self.cancel_btn)
        row.addWidget(self.dismiss_btn)
        lay.addLayout(row)
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        lay.addWidget(self.bar)
        self.err = _lbl("", "bad", wrap=True)
        self.err.setTextInteractionFlags(Qt.TextSelectableByMouse)
        lay.addWidget(self.err)
        self.resume_btn.clicked.connect(lambda: view.controller.resume_job(view.log, job["id"]))
        self.cancel_btn.clicked.connect(lambda: view.controller.cancel_job(job["id"]))
        self.dismiss_btn.clicked.connect(lambda: view.remove_item(job["id"]))
        self.refresh()

    def refresh(self, rtf: float = 0.0, eta=None):
        j = self.job
        state = j.get("state", "queued")
        active = self.view.controller.is_active(j["id"])
        if state in ("running", "queued") and not active:
            state = "interrupted"
        total, done = int(j.get("total") or 0), int(j.get("done") or 0)
        self.bar.setMaximum(max(1, total))
        self.bar.setValue(done)
        s = j.get("settings", {})
        what = f"{s.get('voice', '')} · {s.get('engine', '')} · {s.get('tone', '')}"
        if state == "running":
            extra = f" · {rtf:.1f}× real-time" if rtf else ""
            extra += f" · ETA {fmt_dur(eta)}" if eta else ""
            text = f"Generating · chunk {done:,} / {total:,}{extra}"
        elif state == "queued":
            text = f"Waiting in queue · {total:,} chunks"
        elif state == "assembling":
            text = "Assembling audio…"
        elif state == "error":
            text = f"Failed at chunk {done:,} / {total:,}"
        elif state == "cancelled":
            text = f"Cancelled at chunk {done:,} / {total:,}"
        elif state == "interrupted":
            text = f"Interrupted at chunk {done:,} / {total:,}"
        else:
            text = state
        self.label.setText(f"{text}   ·   {what}")
        self.err.setText(j.get("error", "") if state == "error" else "")
        self.err.setVisible(state == "error" and bool(j.get("error")))
        self.setProperty("state", state)
        self.style().unpolish(self)
        self.style().polish(self)
        running = state in ("running", "queued", "assembling")
        self.cancel_btn.setVisible(running)
        self.resume_btn.setVisible(not running)
        self.dismiss_btn.setVisible(not running)


class AudioCard(QFrame):
    def __init__(self, view: "ChatView", item: dict):
        super().__init__()
        self.setObjectName("AudioCard")
        self.view, self.item = view, item
        files = item.get("files", [])
        self.paths = [f["path"] for f in files]
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 10, 12, 8)
        lay.setSpacing(6)
        self.play_btns: list[tuple[str, QToolButton]] = []

        if len(files) == 1:
            row = QHBoxLayout()
            b = self._play_button(0)
            row.addWidget(b)
            self.wave = Waveform(self, bars=110, height=28)
            self.wave.load(files[0]["path"])
            self.wave.seek.connect(lambda f: view.controller.play(self.paths, 0, f))
            row.addWidget(self.wave, 1)
            lay.addLayout(row)
        else:
            total = sum(f.get("dur", 0) for f in files)
            row = QHBoxLayout()
            row.addWidget(self._play_button(0, all_files=True))
            row.addWidget(_lbl(f"{len(files)} files · {fmt_dur(total)} total", "h1"), 1)
            lay.addLayout(row)
            shown = files if len(files) <= 8 else files[:6]
            for i, f in enumerate(shown):
                lay.addLayout(self._file_row(i, f))
            if len(files) > len(shown):
                more = _gbtn(f"Show all {len(files)} files")
                lay.addWidget(more, 0, Qt.AlignLeft)

                def expand():
                    more.hide()
                    for i in range(len(shown), len(files)):
                        lay.insertLayout(lay.count() - 2, self._file_row(i, files[i]))
                more.clicked.connect(expand)

        meta = QHBoxLayout()
        meta.setSpacing(14)
        dur = sum(f.get("dur", 0) for f in files)
        first = Path(files[0]["path"]) if files else None
        rel = self._rel(first) if first else ""
        for t in (f"{item.get('voice', '')} · {item.get('engine', '')}", f"tone {item.get('tone', '')}",
                  f"speed {item.get('speed', '')}", fmt_dur(dur) if len(files) == 1 else "", rel if len(files) == 1 else ""):
            if t:
                meta.addWidget(_lbl(t, "faint"))
        meta.addStretch()
        self.star = _tbtn("star-on" if item.get("star") else "star", "Star this take",
                          T["accent"] if item.get("star") else None)
        b_open = _tbtn("folder-open", "Show in folder")
        b_regen = _tbtn("regen", "Generate a new take with current settings")
        b_del = _tbtn("trash", "Remove from chat (files are kept)")
        for b in (self.star, b_open, b_regen, b_del):
            meta.addWidget(b)
        lay.addLayout(meta)
        if any(not Path(p).exists() for p in self.paths):
            lay.addWidget(_lbl("Some files were moved or deleted.", "warn"))
        self.star.clicked.connect(self._toggle_star)
        b_open.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(first.parent))) if first else None)
        b_regen.clicked.connect(self._regen)
        b_del.clicked.connect(lambda: view.remove_item(item["id"]))

    def _rel(self, p: Path) -> str:
        try:
            return str(p.relative_to(self.view.project.root))
        except ValueError:
            return str(p)

    def _play_button(self, idx: int, all_files: bool = False) -> QToolButton:
        b = QToolButton()
        b.setFixedSize(28, 28)
        b.setIcon(icon("play", T["on_accent"]))
        b.setStyleSheet(f"QToolButton{{background:{T['accent']};border-radius:14px;}}"
                        f"QToolButton:hover{{background:#f0b563;}}")
        b.setCursor(Qt.PointingHandCursor)
        b.setFocusPolicy(Qt.NoFocus)      # Space is the global play/pause key, not "click this button"
        b.setToolTip("Play all" if all_files else "Play")
        path = self.paths[idx]

        def clicked():
            ctl = self.view.controller
            if ctl.player_path() in (self.paths if all_files else [path]) and ctl.player_playing():
                ctl.toggle_player()
            else:
                ctl.play(self.paths, idx)
        b.clicked.connect(clicked)
        self.play_btns.append((path if not all_files else "*", b))
        return b

    def _file_row(self, i: int, f: dict) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(8)
        b = _tbtn("play", "Play from here", T["accent"])
        b.clicked.connect(lambda: self.view.controller.play(self.paths, i))
        row.addWidget(b)
        name = f.get("title") or Path(f["path"]).stem
        row.addWidget(_lbl(f"{i + 1:02d}  {name}"), 1)
        row.addWidget(_lbl(fmt_dur(f.get("dur", 0)), "faint"))
        return row

    def set_playing(self, path: str, playing: bool) -> None:
        for p, b in self.play_btns:
            on = playing and (path == p or (p == "*" and path in self.paths))
            b.setIcon(icon("pause" if on else "play", T["on_accent"]))

    def _toggle_star(self):
        new = not self.item.get("star")
        self.view.log.edit(self.item["id"], star=new)
        self.item["star"] = new
        self.star.setIcon(icon("star-on" if new else "star", T["accent"] if new else None))

    def _regen(self):
        t = self.view.log.items.get(self.item.get("of"))
        if t:
            self.view.controller.generate_text(t, ask_sections=False)


# ============================================================================ composer

class Composer(QFrame):
    def __init__(self, view: "ChatView"):
        super().__init__()
        self.setObjectName("Composer")
        self.view = view
        self.attachments: list[tuple[str, str]] = []   # (path, content)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 10, 16, 12)
        lay.setSpacing(8)
        self.att_row = QHBoxLayout()
        self.att_row.setSpacing(6)
        self.att_row.addStretch()
        lay.addLayout(self.att_row)
        self.edit = QPlainTextEdit()
        self.edit.setObjectName("ComposerEdit")
        self.edit.setPlaceholderText("Type or paste text or Markdown, or drop .txt / .md files here…   "
                                     "(Ctrl+Enter to generate)")
        self.edit.setFixedHeight(110)
        self.edit.setAcceptDrops(False)
        lay.addWidget(self.edit)
        row = QHBoxLayout()
        row.setSpacing(6)
        self.attach_btn = QPushButton(icon("attach"), " Attach file")
        self.fmt = QComboBox()
        self.fmt.addItem("Auto-detect", "auto")
        self.fmt.addItem("Markdown", "markdown")
        self.fmt.addItem("Plain text", "plain")
        self.fmt.setToolTip("How to read the text. Auto: .md files and text with # headings are Markdown.")
        self.chips = _lbl("", "faint")
        self.preview_btn = QPushButton(icon("eye"), " Preview")
        self.preview_btn.setToolTip("Speak the first sentences with the current settings (Ctrl+P)")
        self.sections_btn = QPushButton(icon("sliders"), " Sections && tone…")
        self.sections_btn.setToolTip("Review sections and set voice/tone per section before generating")
        self.gen_btn = QPushButton("Generate")
        self.gen_btn.setProperty("role", "primary")
        for w in (self.attach_btn, self.fmt, self.chips):
            row.addWidget(w)
        row.addStretch()
        for w in (self.preview_btn, self.sections_btn, self.gen_btn):
            row.addWidget(w)
        lay.addLayout(row)
        self.attach_btn.clicked.connect(self.pick_files)
        self.gen_btn.clicked.connect(lambda: view.controller.generate_from_composer(False))
        self.sections_btn.clicked.connect(lambda: view.controller.generate_from_composer(True))
        self.preview_btn.clicked.connect(view.controller.preview_composer)
        for seq, fn in (("Ctrl+Return", lambda: view.controller.generate_from_composer(False)),
                        ("Ctrl+Enter", lambda: view.controller.generate_from_composer(False)),
                        ("Ctrl+Shift+Return", lambda: view.controller.generate_from_composer(True)),
                        ("Ctrl+P", view.controller.preview_composer)):
            QShortcut(QKeySequence(seq), self.edit, activated=fn, context=Qt.WidgetWithChildrenShortcut)

    def set_chips(self, gen: dict) -> None:
        self.chips.setText(f"  {gen.get('voice')}  ·  {gen.get('tone')}  ·  {gen.get('speed'):.2f}×  ·  "
                           f"→ {gen.get('output_dir')}  ·  {gen.get('format', '').upper()}")

    def pick_files(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(self, "Attach text files", str(Path.home()),
                                                "Text and Markdown (*.txt *.md *.markdown *.text);;All files (*)")
        for p in paths:
            self.add_file(p)

    def add_file(self, path: str) -> None:
        p = Path(path)
        try:
            if p.stat().st_size > MAX_ATTACH:
                raise ValueError("file is larger than 200 MB")
            raw = p.read_bytes()
            if b"\x00" in raw[:4096]:
                raise ValueError("this does not look like a text file")
            try:
                content = raw.decode("utf-8-sig")
            except UnicodeDecodeError:
                content = raw.decode("latin-1")
        except (OSError, ValueError) as e:
            QMessageBox.warning(self, "Cannot attach file", f"{p.name}: {e}")
            return
        self.attachments.append((str(p), content))
        chip = QFrame()
        chip.setObjectName("Attachment")
        cl = QHBoxLayout(chip)
        cl.setContentsMargins(8, 3, 4, 3)
        ic = QLabel()
        ic.setPixmap(icon("file").pixmap(14, 14))
        cl.addWidget(ic)
        cl.addWidget(QLabel(p.name))
        cl.addWidget(_lbl(f"{len(content.split()):,} words · {_human_bytes(len(raw))}", "faint"))
        x = _tbtn("x", "Remove")
        cl.addWidget(x)
        entry = self.attachments[-1]

        def remove():
            if entry in self.attachments:
                self.attachments.remove(entry)
            chip.deleteLater()
        x.clicked.connect(remove)
        self.att_row.insertWidget(self.att_row.count() - 1, chip)

    def clear(self) -> None:
        self.edit.clear()
        self.attachments.clear()
        while self.att_row.count() > 1:
            w = self.att_row.takeAt(0).widget()
            if w:
                w.deleteLater()


# ============================================================================ view

class ChatView(QWidget):
    def __init__(self, controller, parent=None):
        super().__init__(parent)
        self.controller = controller
        self.project: Project | None = None
        self.log: ChatLog | None = None
        self.job_cards: dict[str, JobCard] = {}
        self.audio_cards: list[AudioCard] = []
        self.setAcceptDrops(True)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        head = QFrame()
        head.setObjectName("ChatHeader")
        hl = QHBoxLayout(head)
        hl.setContentsMargins(16, 10, 16, 10)
        self.crumb = _lbl("", "crumb")
        self.title = _lbl("", "h1")
        hl.addWidget(self.crumb)
        hl.addWidget(self.title)
        hl.addStretch()
        self.open_out = QPushButton(icon("folder-open"), " Open output folder")
        self.more = _tbtn("dots", "Chat options")
        hl.addWidget(self.open_out)
        hl.addWidget(self.more)
        lay.addWidget(head)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.inner = QWidget()
        self.vbox = QVBoxLayout(self.inner)
        self.vbox.setContentsMargins(16, 16, 16, 16)
        self.vbox.setSpacing(12)
        self.vbox.addStretch()
        self.scroll.setWidget(self.inner)
        lay.addWidget(self.scroll, 1)
        self.empty = QLabel("Pick a chat on the left, or press Ctrl+N for a new one.")
        self.empty.setObjectName("Empty")
        self.empty.setAlignment(Qt.AlignCenter)
        lay.addWidget(self.empty, 1)

        self.composer = Composer(self)
        lay.addWidget(self.composer)
        self.open_out.clicked.connect(self._open_output)
        self.more.clicked.connect(self._chat_menu)
        self.set_chat(None, None)

    # ------------------------------------------------------------------ binding
    def set_chat(self, project: Project | None, log: ChatLog | None) -> None:
        self.project, self.log = project, log
        has = log is not None
        self.scroll.setVisible(has)
        self.composer.setVisible(has)
        self.empty.setVisible(not has)
        self.open_out.setEnabled(has)
        self.more.setEnabled(has)
        if has:
            self.crumb.setText(f"{project.name}  /")
            self.title.setText(log.title)
        else:
            self.crumb.setText("")
            self.title.setText("Voxdesk")
        self.rebuild()

    def rebuild(self, keep_scroll: bool = False) -> None:
        bar = self.scroll.verticalScrollBar()
        at_bottom = bar.value() >= bar.maximum() - 30
        old = bar.value()
        while self.vbox.count() > 1:
            w = self.vbox.takeAt(0).widget()
            if w:
                w.deleteLater()
        self.job_cards.clear()
        self.audio_cards.clear()
        if not self.log:
            return
        self.title.setText(self.log.title)
        items = list(self.log.items.values())
        if not items:
            hint = _lbl("Nothing here yet. Paste text or Markdown below, or attach .txt / .md files.\n"
                        "Tip: add <!-- tts: tone=calm --> above a heading to change the tone of that section.",
                        "muted", wrap=True)
            hint.setAlignment(Qt.AlignCenter)
            self.vbox.insertWidget(self.vbox.count() - 1, hint)
        # show each text followed by its jobs and audio takes
        children: dict[str, list[dict]] = {}
        texts = {i["id"] for i in items if i.get("type") == "text"}
        ordered = []
        for it in items:
            if it.get("type") in ("job", "audio") and it.get("of") in texts:
                children.setdefault(it["of"], []).append(it)
        for it in items:
            if it.get("type") == "text":
                ordered.append(it)
                ordered.extend(children.get(it["id"], []))
            elif it.get("of") not in texts:
                ordered.append(it)
        for it in ordered:
            t = it.get("type")
            if t == "text":
                w = TextCard(self, it)
            elif t == "job":
                if it.get("state") == "done":
                    continue
                w = JobCard(self, it)
                self.job_cards[it["id"]] = w
            elif t == "audio":
                w = AudioCard(self, it)
                self.audio_cards.append(w)
            else:
                continue
            self.vbox.insertWidget(self.vbox.count() - 1, w)
        self.set_playing(self.controller.player_path(), self.controller.player_playing())
        if keep_scroll and not at_bottom:
            QTimer.singleShot(0, lambda: bar.setValue(old))
        else:
            QTimer.singleShot(30, lambda: bar.setValue(bar.maximum()))

    def update_job(self, job_id: str, rtf: float = 0.0, eta=None) -> None:
        card = self.job_cards.get(job_id)
        if card:
            card.job = self.log.items.get(job_id, card.job)
            card.refresh(rtf, eta)

    def set_playing(self, path: str, playing: bool) -> None:
        for c in self.audio_cards:
            c.set_playing(path, playing)

    def set_composer(self, text: str) -> None:
        self.composer.edit.setPlainText(text)
        self.composer.edit.setFocus()

    def remove_item(self, item_id: str) -> None:
        if self.log:
            self.log.delete(item_id)
            self.rebuild(keep_scroll=True)

    # ------------------------------------------------------------------ drag & drop
    def dragEnterEvent(self, e):
        if self.log and e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        for url in e.mimeData().urls():
            if url.isLocalFile():
                self.composer.add_file(url.toLocalFile())

    # ------------------------------------------------------------------ menus
    def _open_output(self):
        if self.project:
            gen = self.controller.current_settings()
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.project.output_path(gen["output_dir"]))))

    def _chat_menu(self):
        if not self.log:
            return
        m = QMenu(self)
        m.addAction(icon("folder-open"), "Open chat folder",
                    lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.log.dir))))
        m.addAction("Compact chat file", self._compact)
        m.exec(self.more.mapToGlobal(self.more.rect().bottomLeft()))

    def _compact(self):
        self.log.compact()
        self.controller.status(f"Compacted {self.log.path.name}")


__all__ = ["ChatView", "TEXT_EXT", "QSizePolicy"]
