"""Per-section voice / tone / speed / skip editor ("Sections & tone")."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox,
                               QHBoxLayout, QHeaderView, QLabel, QPushButton, QStyledItemDelegate,
                               QTableWidget, QTableWidgetItem, QVBoxLayout)

from ..text.chunker import estimate_seconds, resolve_section_settings
from ..text.parse import Section
from ..text.tone import TONES
from .theme import T

COL_TITLE, COL_WORDS, COL_TEXT, COL_VOICE, COL_TONE, COL_SPEED, COL_SKIP, COL_EFF = range(8)
INHERIT = "— inherit —"


def fmt_dur(sec: float) -> str:
    m, s = divmod(int(sec), 60)
    h, m = divmod(m, 60)
    return f"{h}h {m:02d}m" if h else f"{m}m {s:02d}s"


class _ComboDelegate(QStyledItemDelegate):
    def __init__(self, options: list[tuple[str, str]], editable=False, parent=None):
        super().__init__(parent)
        self.options, self.editable = options, editable

    def createEditor(self, parent, option, index):
        cb = QComboBox(parent)
        cb.setEditable(self.editable)
        for label, data in self.options:
            cb.addItem(label, data)
        return cb

    def setEditorData(self, cb, index):
        v = index.data(Qt.UserRole) or ""
        i = cb.findData(v)
        if i >= 0:
            cb.setCurrentIndex(i)
        elif self.editable:
            cb.setEditText(v)

    def setModelData(self, cb, model, index):
        i = cb.findText(cb.currentText())
        val = cb.itemData(i) if i >= 0 else cb.currentText().strip()
        model.setData(index, val or "", Qt.UserRole)
        model.setData(index, INHERIT if not val else (cb.itemText(i) if i >= 0 else val), Qt.DisplayRole)


class _SpeedDelegate(QStyledItemDelegate):
    def createEditor(self, parent, option, index):
        sp = QDoubleSpinBox(parent)
        sp.setRange(0.0, 3.0)
        sp.setSingleStep(0.05)
        sp.setSpecialValueText("inherit")
        return sp

    def setEditorData(self, sp, index):
        sp.setValue(float(index.data(Qt.UserRole) or 0))

    def setModelData(self, sp, model, index):
        v = round(sp.value(), 2)
        model.setData(index, v if v >= 0.3 else 0, Qt.UserRole)
        model.setData(index, f"{v:.2f}×" if v >= 0.3 else INHERIT, Qt.DisplayRole)


class SectionsDialog(QDialog):
    def __init__(self, sections: list[Section], base: dict, voices: list, overrides: dict | None = None,
                 title: str = "", parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"Sections & tone – {title}" if title else "Sections & tone")
        self.resize(1040, 640)
        self.sections, self.base = sections, base
        overrides = {int(k): v for k, v in (overrides or {}).items()}

        lay = QVBoxLayout(self)
        intro = QLabel("Double-click a cell to change voice, tone or speed for a section. Values from "
                       "<code>&lt;!-- tts: … --&gt;</code> directives in the text are shown in “From text”; "
                       "anything you set here wins. Sub-sections are listed separately.")
        intro.setWordWrap(True)
        intro.setProperty("role", "muted")
        lay.addWidget(intro)

        bulk = QHBoxLayout()
        bulk.addWidget(QLabel("Selected rows:"))
        self.bulk_tone = QComboBox()
        self.bulk_tone.addItem(INHERIT, "")
        for k, t in TONES.items():
            self.bulk_tone.addItem(t.label, k)
        apply_tone = QPushButton("Set tone")
        skip_btn = QPushButton("Skip")
        unskip_btn = QPushButton("Include")
        clear_btn = QPushButton("Clear overrides")
        for w in (self.bulk_tone, apply_tone, skip_btn, unskip_btn, clear_btn):
            bulk.addWidget(w)
        bulk.addStretch()
        lay.addLayout(bulk)

        self.table = QTableWidget(len(sections), 8)
        self.table.setHorizontalHeaderLabels(["Section", "Words", "From text", "Voice", "Tone", "Speed",
                                              "Skip", "Result"])
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.DoubleClicked | QAbstractItemView.SelectedClicked)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(COL_TITLE, QHeaderView.Stretch)
        for c, w in ((COL_WORDS, 70), (COL_TEXT, 170), (COL_VOICE, 150), (COL_TONE, 110), (COL_SPEED, 80),
                     (COL_SKIP, 50), (COL_EFF, 200)):
            hh.setSectionResizeMode(c, QHeaderView.Interactive)
            self.table.setColumnWidth(c, w)
        voice_opts = [(INHERIT, "")] + [(v.label(), v.id) for v in voices]
        tone_opts = [(INHERIT, "")] + [(t.label, k) for k, t in TONES.items()]
        self.table.setItemDelegateForColumn(COL_VOICE, _ComboDelegate(voice_opts, editable=True, parent=self))
        self.table.setItemDelegateForColumn(COL_TONE, _ComboDelegate(tone_opts, parent=self))
        self.table.setItemDelegateForColumn(COL_SPEED, _SpeedDelegate(self))
        self._voice_label = dict((d, lb) for lb, d in voice_opts)
        self._tone_label = dict((d, lb) for lb, d in tone_opts)

        self.table.blockSignals(True)
        for r, s in enumerate(sections):
            o = overrides.get(s.index, {})
            indent = "    " * max(0, s.level - 1)
            t = QTableWidgetItem(f"{indent}{'↳ ' if s.cont else ''}{s.title}")
            t.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            t.setToolTip(" ".join(b.text for b in s.blocks[:3])[:400])
            if s.level == 1:
                f = t.font()
                f.setBold(True)
                t.setFont(f)
            w = QTableWidgetItem(f"{s.words:,}")
            w.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            w.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            d = QTableWidgetItem(" ".join(f"{k}={v}" for k, v in s.directives.items()) or "")
            d.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            d.setForeground(QColor(T["info"]))
            self.table.setItem(r, COL_TITLE, t)
            self.table.setItem(r, COL_WORDS, w)
            self.table.setItem(r, COL_TEXT, d)
            self._set_cell(r, COL_VOICE, o.get("voice", ""))
            self._set_cell(r, COL_TONE, o.get("tone", ""))
            self._set_cell(r, COL_SPEED, o.get("speed", 0))
            sk = QTableWidgetItem()
            sk.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable | Qt.ItemIsUserCheckable)
            sk.setCheckState(Qt.Checked if o.get("skip") else Qt.Unchecked)
            self.table.setItem(r, COL_SKIP, sk)
            e = QTableWidgetItem()
            e.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            self.table.setItem(r, COL_EFF, e)
        self.table.blockSignals(False)
        lay.addWidget(self.table, 1)

        self.summary = QLabel()
        self.summary.setProperty("role", "mono")
        bb = QDialogButtonBox()
        self.ok_btn = bb.addButton("Generate", QDialogButtonBox.AcceptRole)
        self.ok_btn.setProperty("role", "primary")
        self.save_btn = bb.addButton("Save only", QDialogButtonBox.ApplyRole)
        bb.addButton(QDialogButtonBox.Cancel)
        foot = QHBoxLayout()
        foot.addWidget(self.summary, 1)
        foot.addWidget(bb)
        lay.addLayout(foot)
        self.generate = True
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        self.save_btn.clicked.connect(self._save_only)

        apply_tone.clicked.connect(lambda: self._bulk(COL_TONE, self.bulk_tone.currentData()))
        skip_btn.clicked.connect(lambda: self._bulk(COL_SKIP, True))
        unskip_btn.clicked.connect(lambda: self._bulk(COL_SKIP, False))
        clear_btn.clicked.connect(self._clear)
        self.table.itemChanged.connect(lambda *_: self._recalc())
        self._recalc()

    def _save_only(self):
        self.generate = False
        self.accept()

    def _set_cell(self, r: int, c: int, val) -> None:
        it = self.table.item(r, c) or QTableWidgetItem()
        it.setData(Qt.UserRole, val)
        if c == COL_SPEED:
            it.setData(Qt.DisplayRole, f"{float(val):.2f}×" if val else INHERIT)
        elif c == COL_VOICE:
            it.setData(Qt.DisplayRole, self._voice_label.get(val, val) if val else INHERIT)
        else:
            it.setData(Qt.DisplayRole, self._tone_label.get(val, val) if val else INHERIT)
        if not val:
            it.setForeground(QColor(T["faint"]))
        else:
            it.setForeground(QColor(T["accent"]))
        self.table.setItem(r, c, it)

    def _bulk(self, col: int, val) -> None:
        rows = sorted({i.row() for i in self.table.selectedIndexes()})
        self.table.blockSignals(True)
        for r in rows:
            if col == COL_SKIP:
                self.table.item(r, COL_SKIP).setCheckState(Qt.Checked if val else Qt.Unchecked)
            else:
                self._set_cell(r, col, val)
        self.table.blockSignals(False)
        self._recalc()

    def _clear(self) -> None:
        self.table.blockSignals(True)
        for r in range(self.table.rowCount()):
            self._set_cell(r, COL_VOICE, "")
            self._set_cell(r, COL_TONE, "")
            self._set_cell(r, COL_SPEED, 0)
            self.table.item(r, COL_SKIP).setCheckState(Qt.Unchecked)
        self.table.blockSignals(False)
        self._recalc()

    def overrides(self) -> dict:
        out = {}
        for r, s in enumerate(self.sections):
            o = {}
            v = self.table.item(r, COL_VOICE).data(Qt.UserRole)
            t = self.table.item(r, COL_TONE).data(Qt.UserRole)
            sp = self.table.item(r, COL_SPEED).data(Qt.UserRole)
            if v:
                o["voice"] = v
            if t:
                o["tone"] = t
            if sp:
                o["speed"] = float(sp)
            if self.table.item(r, COL_SKIP).checkState() == Qt.Checked:
                o["skip"] = True
            if o:
                out[str(s.index)] = o
        return out

    def _recalc(self) -> None:
        ov = {int(k): v for k, v in self.overrides().items()}
        total_w, total_s, skipped = 0, 0.0, 0
        self.table.blockSignals(True)
        for r, s in enumerate(self.sections):
            eff = resolve_section_settings(s, self.base, ov.get(s.index))
            item = self.table.item(r, COL_EFF)
            if eff["skip"]:
                item.setText("skipped")
                item.setForeground(QColor(T["bad"]))
                skipped += 1
            else:
                item.setText(f"{eff['voice']} · {eff['tone']} · {eff['speed']:.2f}×")
                item.setForeground(QColor(T["muted"]))
                total_w += s.words
                total_s += estimate_seconds(s.words, eff["speed"])
        self.table.blockSignals(False)
        self.summary.setText(f"{len(self.sections)} sections · {skipped} skipped · {total_w:,} words · "
                             f"≈ {fmt_dur(total_s)} of audio")
