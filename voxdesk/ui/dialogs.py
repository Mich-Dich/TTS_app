"""Smaller dialogs: text viewer, settings, Piper voice download, about."""
from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import QProcess, Qt
from PySide6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QHBoxLayout,
                               QLabel, QLineEdit, QListWidget, QPlainTextEdit, QPushButton, QVBoxLayout, QWidget)

from ..engines import ENGINES
from ..engines.piper_engine import SUGGESTED
from .theme import mono_font


class TextViewer(QDialog):
    def __init__(self, title: str, text: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(820, 720)
        lay = QVBoxLayout(self)
        ed = QPlainTextEdit()
        ed.setReadOnly(True)
        ed.setFont(mono_font(10))
        ed.setPlainText(text)
        ed.setLineWrapMode(QPlainTextEdit.WidgetWidth)
        lay.addWidget(ed)
        info = QLabel(f"{len(text):,} characters · {len(text.split()):,} words")
        info.setProperty("role", "faint")
        bb = QDialogButtonBox(QDialogButtonBox.Close)
        bb.rejected.connect(self.reject)
        row = QHBoxLayout()
        row.addWidget(info, 1)
        row.addWidget(bb)
        lay.addLayout(row)


class SettingsDialog(QDialog):
    def __init__(self, settings: dict, device_info: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Settings")
        self.resize(640, 360)
        self.s = dict(settings)
        lay = QVBoxLayout(self)
        form = QFormLayout()
        form.setSpacing(10)
        self.workspace = self._path_row(self.s["workspace"])
        self.piper = self._path_row(self.s["piper_voice_dir"])
        self.refs = self._path_row(self.s["chatterbox_ref_dir"])
        self.device = QComboBox()
        for k, t in (("auto", "Automatic (use NVIDIA GPU if available)"), ("cpu", "CPU only"),
                     ("cuda", "NVIDIA GPU (CUDA)")):
            self.device.addItem(t, k)
        self.device.setCurrentIndex(max(0, self.device.findData(self.s.get("device", "auto"))))
        form.addRow("Workspace folder", self.workspace[0])
        form.addRow("Piper voice folder", self.piper[0])
        form.addRow("Voice clips for cloning", self.refs[0])
        form.addRow("Compute device", self.device)
        dev = QLabel(f"Detected: {device_info or 'starting…'}")
        dev.setProperty("role", "faint")
        form.addRow("", dev)
        lay.addLayout(form)
        eng = QLabel("<br>".join(
            f"<b>{c.name}</b> – {'installed' if c.is_available()[0] else 'not installed: <code>' + c.is_available()[1] + '</code>'}"
            f" · {c.license}" for c in ENGINES.values()))
        eng.setTextFormat(Qt.RichText)
        eng.setWordWrap(True)
        lay.addSpacing(8)
        lay.addWidget(eng)
        note = QLabel("Changing the workspace or device restarts the synthesis process.")
        note.setProperty("role", "faint")
        lay.addWidget(note)
        lay.addStretch()
        bb = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def _path_row(self, value: str):
        holder = QWidget()
        w = QHBoxLayout(holder)
        w.setContentsMargins(0, 0, 0, 0)
        ed = QLineEdit(value)
        b = QPushButton("Browse…")
        b.clicked.connect(lambda: self._browse(ed))
        w.addWidget(ed, 1)
        w.addWidget(b)
        return holder, ed

    def _browse(self, ed: QLineEdit):
        d = QFileDialog.getExistingDirectory(self, "Choose folder", ed.text())
        if d:
            ed.setText(d)

    def values(self) -> dict:
        self.s.update(workspace=self.workspace[1].text().strip(), piper_voice_dir=self.piper[1].text().strip(),
                      chatterbox_ref_dir=self.refs[1].text().strip(), device=self.device.currentData())
        return self.s


class PiperVoicesDialog(QDialog):
    """Runs `python -m piper.download_voices NAME --data-dir DIR` in a QProcess."""

    def __init__(self, voice_dir: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Get Piper voices")
        self.resize(560, 460)
        self.voice_dir = voice_dir
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel(f"Voices are saved to:\n{voice_dir}"))
        self.list = QListWidget()
        self.list.addItems(SUGGESTED)
        lay.addWidget(self.list, 1)
        row = QHBoxLayout()
        self.custom = QLineEdit(placeholderText="…or type a voice name, e.g. nb_NO-talesyntese-medium")
        row.addWidget(self.custom, 1)
        self.dl = QPushButton("Download")
        self.dl.setProperty("role", "primary")
        row.addWidget(self.dl)
        lay.addLayout(row)
        self.log = QPlainTextEdit(readOnly=True)
        self.log.setFont(mono_font(9))
        self.log.setMaximumHeight(120)
        lay.addWidget(self.log)
        link = QLabel('Browse all voices: <a href="https://huggingface.co/rhasspy/piper-voices">'
                      'huggingface.co/rhasspy/piper-voices</a>')
        link.setOpenExternalLinks(True)
        lay.addWidget(link)
        bb = QDialogButtonBox(QDialogButtonBox.Close)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self.proc = QProcess(self)
        self.proc.setProcessChannelMode(QProcess.MergedChannels)
        self.proc.readyReadStandardOutput.connect(
            lambda: self.log.appendPlainText(bytes(self.proc.readAllStandardOutput()).decode(errors="replace")))
        self.proc.finished.connect(self._done)
        self.dl.clicked.connect(self._download)

    def _download(self):
        name = self.custom.text().strip() or (self.list.currentItem().text() if self.list.currentItem() else "")
        if not name:
            return
        Path(self.voice_dir).mkdir(parents=True, exist_ok=True)
        self.dl.setEnabled(False)
        self.log.appendPlainText(f"Downloading {name} …")
        self.proc.start(sys.executable, ["-m", "piper.download_voices", name, "--data-dir", self.voice_dir])

    def _done(self, code, _status):
        self.dl.setEnabled(True)
        self.log.appendPlainText("Done." if code == 0 else f"Failed (exit code {code}). Is piper-tts installed?")
