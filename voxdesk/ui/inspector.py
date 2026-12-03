"""Right panel: generation settings for the current project + job queue."""
from __future__ import annotations

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFormLayout, QHBoxLayout, QLabel, QListWidget,
                               QListWidgetItem, QPushButton, QScrollArea, QSlider, QVBoxLayout, QWidget)

from ..audio.assemble import FORMATS, has_ffmpeg
from ..engines import ENGINES
from ..store.project import DEFAULT_GEN, Project
from ..text.tone import TONES
from .icons import icon


def _label(text: str) -> QLabel:
    lb = QLabel(text.upper())
    lb.setProperty("role", "section")
    return lb


class LabeledSlider(QWidget):
    valueChanged = Signal(float)

    def __init__(self, lo: float, hi: float, step: float, fmt: str, parent=None):
        super().__init__(parent)
        self.lo, self.step, self.fmt = lo, step, fmt
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 2, 0, 0)
        lay.setSpacing(2)
        self.s = QSlider(Qt.Horizontal)
        self.s.setRange(0, int(round((hi - lo) / step)))
        row = QHBoxLayout()
        self.l_lo, self.l_val, self.l_hi = QLabel(fmt.format(lo)), QLabel(), QLabel(fmt.format(hi))
        for lb in (self.l_lo, self.l_val, self.l_hi):
            lb.setProperty("role", "faint")
        row.addWidget(self.l_lo)
        row.addStretch()
        row.addWidget(self.l_val)
        row.addStretch()
        row.addWidget(self.l_hi)
        lay.addWidget(self.s)
        lay.addLayout(row)
        self.s.valueChanged.connect(self._changed)

    def value(self) -> float:
        return round(self.lo + self.s.value() * self.step, 3)

    def setValue(self, v: float) -> None:
        self.s.setValue(int(round((float(v) - self.lo) / self.step)))
        self._changed()

    def _changed(self, *_):
        self.l_val.setText(self.fmt.format(self.value()))
        self.valueChanged.emit(self.value())


class Inspector(QWidget):
    changed = Signal(dict)
    cancel_job = Signal(str)
    piper_voices_requested = Signal()
    clone_voice_requested = Signal()

    def __init__(self, app_settings: dict, parent=None):
        super().__init__(parent)
        self.setObjectName("Inspector")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.app_settings = app_settings
        self.project: Project | None = None
        self._loading = False
        self._save_timer = QTimer(self, singleShot=True, interval=400)
        self._save_timer.timeout.connect(self._save)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        outer.addWidget(scroll)
        body = QWidget()
        body.setObjectName("Inspector")
        body.setAttribute(Qt.WA_StyledBackground, True)
        scroll.setWidget(body)
        lay = QVBoxLayout(body)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(5)

        self.project_label = QLabel("")
        self.project_label.setProperty("role", "faint")
        lay.addWidget(self.project_label)

        lay.addWidget(_label("Engine"))
        self.engine = QComboBox()
        for eid, cls in ENGINES.items():
            ok, hint = cls.is_available()
            self.engine.addItem(cls.name + ("" if ok else "  (not installed)"), eid)
            idx = self.engine.count() - 1
            self.engine.setItemData(idx, f"{cls.note}\nLicence: {cls.license}" + ("" if ok else f"\nInstall: {hint}"),
                                    Qt.ToolTipRole)
            if not ok:
                self.engine.model().item(idx).setEnabled(False)
        lay.addWidget(self.engine)
        self.engine_note = QLabel()
        self.engine_note.setWordWrap(True)
        self.engine_note.setProperty("role", "faint")
        lay.addWidget(self.engine_note)

        lay.addSpacing(6)
        lay.addWidget(_label("Voice"))
        vrow = QHBoxLayout()
        self.voice = QComboBox()
        self.voice.setEditable(True)
        self.voice.setInsertPolicy(QComboBox.NoInsert)
        self.voice.setToolTip("Pick a voice. Kokoro: blend voices by typing e.g. af_heart,af_bella")
        self.voice_more = QPushButton(icon("plus"), "")
        self.voice_more.setToolTip("Get Piper voices…")
        self.voice_more.setFixedWidth(34)
        vrow.addWidget(self.voice, 1)
        vrow.addWidget(self.voice_more)
        lay.addLayout(vrow)

        lay.addSpacing(6)
        lay.addWidget(_label("Tone"))
        self.tone = QComboBox()
        for k, t in TONES.items():
            self.tone.addItem(t.label, k)
            self.tone.setItemData(self.tone.count() - 1,
                                  f"speed ×{t.speed}, pauses ×{t.pause}, expressiveness {t.expressiveness}",
                                  Qt.ToolTipRole)
        lay.addWidget(self.tone)

        lay.addSpacing(6)
        lay.addWidget(_label("Speed"))
        self.speed = LabeledSlider(0.5, 2.0, 0.05, "{:.2f}×")
        lay.addWidget(self.speed)
        lay.addWidget(_label("Pause after paragraph"))
        self.ppause = LabeledSlider(0, 2000, 50, "{:.0f} ms")
        lay.addWidget(self.ppause)
        lay.addWidget(_label("Pause after heading"))
        self.hpause = LabeledSlider(0, 3000, 50, "{:.0f} ms")
        lay.addWidget(self.hpause)

        lay.addSpacing(6)
        lay.addWidget(_label("Output"))
        form = QFormLayout()
        form.setContentsMargins(0, 0, 0, 0)
        form.setSpacing(6)
        self.output = QComboBox()
        self.format = QComboBox()
        for k, v in FORMATS.items():
            self.format.addItem(v, k)
            if k in ("mp3", "ogg") and not has_ffmpeg():
                self.format.model().item(self.format.count() - 1).setEnabled(False)
                self.format.setItemData(self.format.count() - 1, "Needs ffmpeg", Qt.ToolTipRole)
        self.split = QComboBox()
        for lvl, txt in ((0, "One file"), (1, "File per # heading"), (2, "File per ## heading"),
                         (3, "File per ### heading")):
            self.split.addItem(txt, lvl)
        form.addRow("Folder", self.output)
        form.addRow("Format", self.format)
        form.addRow("Split", self.split)
        lay.addLayout(form)
        self.subtitles = QCheckBox("Write subtitles (.srt)")
        self.read_code = QCheckBox("Read code blocks")
        self.read_tables = QCheckBox("Read tables")
        self.chapters = QCheckBox("Detect “Chapter …” in plain text")
        for cb in (self.subtitles, self.read_code, self.read_tables, self.chapters):
            lay.addWidget(cb)

        lay.addSpacing(10)
        lay.addWidget(_label("Queue"))
        self.queue = QListWidget()
        self.queue.setMaximumHeight(150)
        self.queue.setToolTip("Running and waiting jobs. Right-click is not needed: select and press Cancel.")
        lay.addWidget(self.queue)
        self.cancel_btn = QPushButton(icon("stop"), " Cancel selected")
        self.cancel_btn.setProperty("role", "danger")
        lay.addWidget(self.cancel_btn)
        lay.addStretch(1)

        # signals
        self.engine.currentIndexChanged.connect(self._engine_changed)
        for w in (self.voice, self.tone, self.output, self.format, self.split):
            w.currentIndexChanged.connect(self._emit)
        self.voice.lineEdit().editingFinished.connect(self._emit)
        for s in (self.speed, self.ppause, self.hpause):
            s.valueChanged.connect(self._emit)
        for cb in (self.subtitles, self.read_code, self.read_tables, self.chapters):
            cb.toggled.connect(self._emit)
        self.voice_more.clicked.connect(lambda: self.clone_voice_requested.emit()
                                        if self.engine.currentData() == "chatterbox"
                                        else self.piper_voices_requested.emit())
        self.cancel_btn.clicked.connect(self._cancel_selected)
        self.setEnabled(False)

    # ------------------------------------------------------------------ project binding
    def set_project(self, p: Project | None) -> None:
        self.project = p
        self.setEnabled(p is not None)
        if p is None:
            return
        self._loading = True
        g = dict(DEFAULT_GEN, **p.defaults)
        self.project_label.setText(f"SETTINGS FOR · {p.name}")
        self.output.clear()
        for name in p.output_names():
            self.output.addItem(name, name)
        self._select(self.engine, g["engine"])
        if self.engine.currentIndex() < 0 or not self._engine_ok(self.engine.currentData()):
            self._select_first_available()
        self._fill_voices()
        self._set_voice(g["voice"])
        self._select(self.tone, g["tone"])
        self.speed.setValue(g["speed"])
        self.ppause.setValue(g["paragraph_pause_ms"])
        self.hpause.setValue(g["heading_pause_ms"])
        self._select(self.output, g["output_dir"])
        self._select(self.format, g["format"])
        self._select(self.split, g["split_level"])
        self.subtitles.setChecked(g["subtitles"])
        self.read_code.setChecked(g["read_code"])
        self.read_tables.setChecked(g["read_tables"])
        self.chapters.setChecked(g.get("plain_chapter_detect", True))
        self._loading = False
        self._update_note()

    def refresh_outputs(self) -> None:
        if self.project:
            self.project.reload()
            cur = self.output.currentData()
            self._loading = True
            self.output.clear()
            for name in self.project.output_names():
                self.output.addItem(name, name)
            self._select(self.output, cur)
            self._loading = False

    def refresh_voices(self, select: str | None = None) -> None:
        cur = self._voice_id()
        self._loading = True
        self._fill_voices()
        self._set_voice(select or cur)
        self._loading = False
        self._update_note()
        if select:
            self._emit()

    def use_engine(self, engine_id: str) -> bool:
        """Switch the engine combo (if that engine is installed)."""
        if not self._engine_ok(engine_id):
            return False
        if self.engine.currentData() != engine_id:
            self._select(self.engine, engine_id)
        return True

    def values(self) -> dict:
        g = dict(DEFAULT_GEN, **(self.project.defaults if self.project else {}))
        g.update({
            "engine": self.engine.currentData(),
            "voice": self._voice_id(),
            "tone": self.tone.currentData(),
            "speed": self.speed.value(),
            "paragraph_pause_ms": int(self.ppause.value()),
            "heading_pause_ms": int(self.hpause.value()),
            "output_dir": self.output.currentData() or (self.project.output_names()[0] if self.project else "drafts"),
            "format": self.format.currentData(),
            "split_level": int(self.split.currentData()),
            "subtitles": self.subtitles.isChecked(),
            "read_code": self.read_code.isChecked(),
            "read_tables": self.read_tables.isChecked(),
            "plain_chapter_detect": self.chapters.isChecked(),
        })
        return g

    def voices(self) -> list:
        cls = ENGINES[self.engine.currentData()]
        return cls.list_voices(self.app_settings)

    # ------------------------------------------------------------------ queue
    def set_queue(self, rows: list[tuple[str, str, str]]) -> None:
        """rows: (job_id, label, state)"""
        sel = self.queue.currentItem().data(Qt.UserRole) if self.queue.currentItem() else None
        self.queue.clear()
        colors = {"running": "#e8a54b", "queued": "#8b93a3", "done": "#6cc08b", "error": "#e0716a",
                  "cancelled": "#5f6878"}
        for jid, label, state in rows:
            it = QListWidgetItem(f"●  {label} · {state}")
            it.setData(Qt.UserRole, jid)
            from PySide6.QtGui import QColor
            it.setForeground(QColor(colors.get(state, "#8b93a3")))
            self.queue.addItem(it)
            if jid == sel:
                self.queue.setCurrentItem(it)
        self.cancel_btn.setEnabled(any(s in ("running", "queued") for _, _, s in rows))

    def _cancel_selected(self) -> None:
        it = self.queue.currentItem() or (self.queue.item(0) if self.queue.count() else None)
        if it:
            self.cancel_job.emit(it.data(Qt.UserRole))

    # ------------------------------------------------------------------ internals
    @staticmethod
    def _select(combo: QComboBox, data) -> None:
        i = combo.findData(data)
        if i >= 0:
            combo.setCurrentIndex(i)

    def _engine_ok(self, eid) -> bool:
        return eid in ENGINES and ENGINES[eid].is_available()[0]

    def _select_first_available(self) -> None:
        for i in range(self.engine.count()):
            if self._engine_ok(self.engine.itemData(i)):
                self.engine.setCurrentIndex(i)
                return

    def _fill_voices(self) -> None:
        self.voice.clear()
        for v in self.voices():
            self.voice.addItem(v.label(), v.id)
        eid = self.engine.currentData()
        self.voice_more.setVisible(eid in ("piper", "chatterbox"))
        self.voice_more.setIcon(icon("mic" if eid == "chatterbox" else "plus"))
        self.voice_more.setToolTip("Add my voice (upload or record a clip)…" if eid == "chatterbox"
                                   else "Get Piper voices…")

    def _voice_id(self) -> str:
        text = self.voice.currentText().strip()
        i = self.voice.findText(text)
        if i >= 0:
            return self.voice.itemData(i)
        return text.split(" (")[0].strip()   # typed blend like "af_heart,af_bella"

    def _set_voice(self, vid: str) -> None:
        i = self.voice.findData(vid)
        if i >= 0:
            self.voice.setCurrentIndex(i)
        elif vid and ENGINES[self.engine.currentData()].supports_voice_blend and "," in vid:
            self.voice.setEditText(vid)
        elif self.voice.count():
            self.voice.setCurrentIndex(0)

    def _engine_changed(self, *_):
        if self._loading:
            return
        self._loading = True
        self._fill_voices()
        self._loading = False
        self._update_note()
        self._emit()

    def _update_note(self) -> None:
        cls = ENGINES.get(self.engine.currentData())
        if not cls:
            return
        note = cls.note
        if not cls.list_voices(self.app_settings):
            note += "\nNo voices found yet."
        self.engine_note.setText(note)
        self.speed.setEnabled(cls.supports_speed)

    def _emit(self, *_):
        if self._loading or not self.project:
            return
        self._save_timer.start()
        self.changed.emit(self.values())

    def _save(self) -> None:
        if self.project:
            self.project.set_defaults(self.values())
