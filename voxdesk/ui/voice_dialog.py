"""“Add my voice”: upload or record a short clip; Chatterbox then speaks in that voice."""
from __future__ import annotations

import os
import tempfile
import time
from pathlib import Path

import numpy as np
import soundfile as sf
from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QDialog, QFileDialog, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QProgressBar,
                               QPushButton, QVBoxLayout)

from ..audio import voiceclip
from ..engines.chatterbox_engine import ChatterboxEngine
from .icons import icon
from .waveform import Waveform

SCRIPT = ("Read this aloud in your normal voice, about 15 seconds:\n\n"
          "“The quick brown fox jumps over the lazy dog. On a quiet morning I like to make a cup of "
          "coffee, open the window and listen to the city waking up. Some days are busy and loud, "
          "others are calm – but there is always something new to learn.”")


class VoiceCloneDialog(QDialog):
    """After exec(): `voice_id` is the file name of the saved clip (a Chatterbox voice id)."""

    def __init__(self, settings: dict, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Add my voice")
        self.resize(620, 560)
        self.settings = settings
        self.voice_id = ""
        self.samples: np.ndarray | None = None
        self.sr = voiceclip.TARGET_SR
        self._tmp = Path(tempfile.gettempdir()) / f"voxdesk-voice-{os.getpid()}.wav"
        self._rec_chunks: list[np.ndarray] = []
        self._rec_fmt = None
        self._rec_src = self._rec_io = None
        self._rec_t0 = 0.0
        self._player = None

        lay = QVBoxLayout(self)
        lay.setSpacing(10)
        intro = QLabel("Upload a recording of your voice or record one here. Voxdesk cleans it up and "
                       "adds it as a voice for the <b>Chatterbox</b> engine, which then reads your texts "
                       "in that voice. Best results: 10–20 s of clear speech, quiet room, no music.")
        intro.setWordWrap(True)
        intro.setTextFormat(Qt.RichText)
        lay.addWidget(intro)
        ok, hint = ChatterboxEngine.is_available()
        if not ok:
            warn = QLabel(f"Chatterbox is not installed yet. The clip is saved anyway; install the engine "
                          f"to use it:  <code>{hint}</code>  (an NVIDIA GPU is strongly recommended).")
            warn.setWordWrap(True)
            warn.setTextFormat(Qt.RichText)
            warn.setProperty("role", "warn")
            lay.addWidget(warn)

        row = QHBoxLayout()
        self.pick_btn = QPushButton(icon("attach"), " Choose audio file…")
        self.rec_btn = QPushButton(icon("mic"), " Record")
        self.rec_btn.setCheckable(True)
        self.rec_time = QLabel("")
        self.rec_time.setProperty("role", "mono")
        row.addWidget(self.pick_btn)
        row.addWidget(self.rec_btn)
        row.addWidget(self.rec_time)
        row.addStretch()
        lay.addLayout(row)
        self.level = QProgressBar()
        self.level.setRange(0, 100)
        self.level.setTextVisible(False)
        self.level.setFixedHeight(6)
        self.level.hide()
        lay.addWidget(self.level)

        self.script = QLabel(SCRIPT)
        self.script.setWordWrap(True)
        self.script.setProperty("role", "muted")
        self.script.hide()
        lay.addWidget(self.script)

        self.wave = Waveform(self, bars=120, height=40)
        lay.addWidget(self.wave)
        self.info = QLabel("No clip yet.")
        self.info.setWordWrap(True)
        self.info.setProperty("role", "faint")
        lay.addWidget(self.info)

        nrow = QHBoxLayout()
        nrow.addWidget(QLabel("Name"))
        self.name = QLineEdit(placeholderText="e.g. Dominik")
        nrow.addWidget(self.name, 1)
        self.listen_btn = QPushButton(icon("play"), " Listen")
        nrow.addWidget(self.listen_btn)
        lay.addLayout(nrow)
        lay.addStretch()

        brow = QHBoxLayout()
        folder = QPushButton(icon("folder-open"), " Voice folder")
        folder.setToolTip(str(ChatterboxEngine.ref_dir(settings)))
        self.save_btn = QPushButton("Save voice")
        self.save_btn.setProperty("role", "primary")
        cancel = QPushButton("Cancel")
        brow.addWidget(folder)
        brow.addStretch()
        brow.addWidget(cancel)
        brow.addWidget(self.save_btn)
        lay.addLayout(brow)

        self.pick_btn.clicked.connect(self._pick)
        self.rec_btn.toggled.connect(self._toggle_record)
        self.listen_btn.clicked.connect(self._listen)
        self.save_btn.clicked.connect(self._save)
        cancel.clicked.connect(self.reject)
        folder.clicked.connect(self._open_folder)
        self.name.textChanged.connect(self._update_buttons)
        self._timer = QTimer(self, interval=100, timeout=self._tick)
        if os.environ.get("VOXDESK_NO_AUDIO"):
            self.rec_btn.setEnabled(False)
            self.listen_btn.setEnabled(False)
        self._update_buttons()

    # ------------------------------------------------------------------ sources
    def _pick(self):
        exts = " ".join(f"*{e}" for e in voiceclip.IMPORT_EXT)
        path, _ = QFileDialog.getOpenFileName(self, "Choose a recording of your voice", str(Path.home()),
                                              f"Audio ({exts});;All files (*)")
        if not path:
            return
        try:
            self._set_clip(voiceclip.prepare(path))
        except Exception as e:  # noqa: BLE001 - show any decoder error to the user
            QMessageBox.warning(self, "Cannot use this file", str(e))
            return
        if not self.name.text().strip():
            self.name.setText(Path(path).stem.replace("_", " ").replace("-", " ")[:40])

    def _set_clip(self, prepared) -> None:
        a, sr, warns = prepared
        self.samples, self.sr = a, sr
        sf.write(str(self._tmp), a, sr, subtype="PCM_16")
        self.wave.load(str(self._tmp))
        dur = a.size / sr
        msg = f"Clip ready: {dur:.1f} s of speech (silence trimmed, volume normalised)."
        if dur >= voiceclip.MAX_SEC - 0.05:
            msg += f" Only the first {voiceclip.MAX_SEC:.0f} s are kept."
        self.info.setText(msg + ("\n⚠ " + "\n⚠ ".join(warns) if warns else ""))
        self.info.setProperty("role", "warn" if warns else "ok")
        self.info.style().unpolish(self.info)
        self.info.style().polish(self.info)
        self._update_buttons()

    # ------------------------------------------------------------------ recording
    def _toggle_record(self, on: bool):
        if on:
            self._start_recording()
        else:
            self._stop_recording()

    def _start_recording(self):
        from PySide6.QtMultimedia import QAudioFormat, QAudioSource, QMediaDevices
        dev = QMediaDevices.defaultAudioInput()
        if dev.isNull():
            QMessageBox.warning(self, "No microphone", "No audio input device was found.")
            self.rec_btn.setChecked(False)
            return
        fmt = QAudioFormat()
        fmt.setSampleRate(voiceclip.TARGET_SR)
        fmt.setChannelCount(1)
        fmt.setSampleFormat(QAudioFormat.Int16)
        if not dev.isFormatSupported(fmt):
            fmt = dev.preferredFormat()
        self._rec_fmt = fmt
        self._rec_chunks = []
        self._rec_src = QAudioSource(dev, fmt, self)
        self._rec_io = self._rec_src.start()
        if self._rec_io is None:
            QMessageBox.warning(self, "Cannot record", "The microphone could not be opened.")
            self.rec_btn.setChecked(False)
            return
        self._rec_io.readyRead.connect(self._read_mic)
        self._rec_t0 = time.monotonic()
        self._timer.start()
        self.rec_btn.setText(" Stop")
        self.rec_btn.setIcon(icon("stop"))
        self.pick_btn.setEnabled(False)
        self.level.show()
        self.script.show()
        self.info.setText(f"Recording from “{dev.description()}”… press Stop when done.")

    def _read_mic(self):
        from PySide6.QtMultimedia import QAudioFormat
        raw = bytes(self._rec_io.readAll())
        if not raw:
            return
        f = self._rec_fmt
        sf_ = f.sampleFormat()
        if sf_ == QAudioFormat.Int16:
            a = np.frombuffer(raw, np.int16).astype(np.float32) / 32768.0
        elif sf_ == QAudioFormat.Int32:
            a = np.frombuffer(raw, np.int32).astype(np.float32) / 2147483648.0
        elif sf_ == QAudioFormat.Float:
            a = np.frombuffer(raw, np.float32).copy()
        else:  # UInt8
            a = (np.frombuffer(raw, np.uint8).astype(np.float32) - 128.0) / 128.0
        ch = max(1, f.channelCount())
        a = a[: a.size - a.size % ch].reshape(-1, ch).mean(axis=1)
        self._rec_chunks.append(a)
        rms = float(np.sqrt(np.mean(a ** 2))) if a.size else 0.0
        self.level.setValue(int(min(100, max(0, (20 * np.log10(rms + 1e-9) + 60) * 100 / 60))))

    def _tick(self):
        el = time.monotonic() - self._rec_t0
        self.rec_time.setText(f"{el:4.1f} s")
        if el >= 60:
            self.rec_btn.setChecked(False)

    def _stop_recording(self):
        self._timer.stop()
        if self._rec_src:
            self._read_mic()
            self._rec_src.stop()
            self._rec_src.deleteLater()
        self._rec_src = self._rec_io = None
        self.rec_btn.setText(" Record again")
        self.rec_btn.setIcon(icon("mic"))
        self.pick_btn.setEnabled(True)
        self.level.hide()
        self.script.hide()
        if self._rec_chunks and self._rec_fmt is not None:
            a = np.concatenate(self._rec_chunks)
            self._set_clip(voiceclip.prepare((a, self._rec_fmt.sampleRate())))
            if not self.name.text().strip():
                self.name.setText("My voice")

    # ------------------------------------------------------------------ actions
    def _listen(self):
        if self.samples is None:
            return
        from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
        if self._player is None:
            self._player = QMediaPlayer(self)
            self._out = QAudioOutput(self)
            self._player.setAudioOutput(self._out)
        self._player.stop()
        self._player.setSource(QUrl())
        self._player.setSource(QUrl.fromLocalFile(str(self._tmp)))
        self._player.play()

    def _update_buttons(self, *_):
        has = self.samples is not None and self.samples.size / self.sr >= voiceclip.MIN_SEC
        self.save_btn.setEnabled(has and bool(self.name.text().strip()))
        self.listen_btn.setEnabled(self.samples is not None and not os.environ.get("VOXDESK_NO_AUDIO"))

    def _save(self):
        if self.samples is None:
            return
        try:
            p = voiceclip.save_clip(self.samples, self.sr, ChatterboxEngine.ref_dir(self.settings),
                                    self.name.text().strip())
        except OSError as e:
            QMessageBox.warning(self, "Cannot save", str(e))
            return
        self.voice_id = p.name
        self.accept()

    def _open_folder(self):
        d = ChatterboxEngine.ref_dir(self.settings)
        d.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(d)))

    def done(self, r):
        if self._rec_src:
            self._rec_src.stop()
        if self._player:
            self._player.stop()
        try:
            self._tmp.unlink()
        except OSError:
            pass
        super().done(r)
