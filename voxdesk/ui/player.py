"""Global player bar: play/pause, waveform seek, playlist (prev/next), rate, volume."""
from __future__ import annotations

import os
from pathlib import Path

from PySide6.QtCore import QEvent, QObject, Qt, QUrl, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtWidgets import (QAbstractSpinBox, QApplication, QComboBox, QHBoxLayout, QLabel, QLineEdit,
                               QPlainTextEdit, QSlider, QTextEdit, QToolButton, QWidget)

from .icons import icon
from .waveform import Waveform


def fmt_time(ms: int) -> str:
    s = max(0, ms) // 1000
    h, rem = divmod(s, 3600)
    m, s = divmod(rem, 60)
    tenth = (max(0, ms) % 1000) // 100
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}.{tenth}"


def _is_text_input(w) -> bool:
    """True if Space typed into this widget should insert a space."""
    for x in (w, w.parentWidget() if w is not None else None):   # parent: spin box / combo editors
        if isinstance(x, (QLineEdit, QAbstractSpinBox)):
            return True
        if isinstance(x, (QPlainTextEdit, QTextEdit)):
            return not x.isReadOnly()
        if isinstance(x, QComboBox) and x.isEditable():
            return True
    return False


class _SpaceToggle(QObject):
    """App-wide filter: plain Space = play/pause in the main window, unless you are typing.

    Without this, Space "clicked" whatever button had focus (often the play button of
    some other card), so it sometimes toggled, sometimes restarted, sometimes did nothing.
    """

    def __init__(self, window, toggle):
        super().__init__(window)
        self.window, self.toggle = window, toggle

    def eventFilter(self, obj, e):
        if e.type() not in (QEvent.KeyPress, QEvent.KeyRelease):
            return False
        if e.key() != Qt.Key_Space or e.modifiers() not in (Qt.NoModifier, Qt.KeypadModifier):
            return False
        if QApplication.activeWindow() is not self.window or QApplication.activePopupWidget():
            return False
        if _is_text_input(QApplication.focusWidget()):
            return False
        if obj is not QApplication.focusWidget() and obj is not self.window:
            return False       # each key event is delivered along a chain; act once
        if e.type() == QEvent.KeyPress and not e.isAutoRepeat():
            self.toggle()
        return True            # swallow press *and* release so no focused button gets clicked


class PlayerBar(QWidget):
    playing_changed = Signal(str, bool)   # path, playing

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("PlayerBar")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setFixedHeight(60)
        self.player = QMediaPlayer(self)
        # VOXDESK_NO_AUDIO=1 skips the audio device (headless tests, broken audio setups)
        self.audio = None if os.environ.get("VOXDESK_NO_AUDIO") else QAudioOutput(self)
        if self.audio:
            self.player.setAudioOutput(self.audio)
            self.audio.setVolume(0.9)
        self.playlist: list[str] = []
        self.index = -1

        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 8, 14, 8)
        lay.setSpacing(10)
        self.prev_btn = QToolButton(icon=icon("prev"), toolTip="Previous file")
        self.play_btn = QToolButton(icon=icon("play", "#0e1014"), toolTip="Play / pause (Space or Ctrl+Space)")
        self.play_btn.setFixedSize(34, 34)
        self.play_btn.setStyleSheet("QToolButton{background:#e4e7ec;border-radius:17px;}"
                                    "QToolButton:hover{background:#ffffff;}")
        self.next_btn = QToolButton(icon=icon("next"), toolTip="Next file")
        self.name = QLabel("Nothing playing")
        self.name.setProperty("role", "mono")
        self.name.setMinimumWidth(140)
        self.name.setMaximumWidth(260)
        self.wave = Waveform(self, bars=220, height=34)
        self.time = QLabel("00:00.0 / 00:00.0")
        self.time.setProperty("role", "mono")
        self.rate = QComboBox()
        for r in ("0.75×", "1.0×", "1.25×", "1.5×", "2.0×"):
            self.rate.addItem(r, float(r[:-1]))
        self.rate.setCurrentIndex(1)
        self.rate.setFixedWidth(74)
        self.vol = QSlider()
        self.vol.setOrientation(Qt.Horizontal)
        self.vol.setRange(0, 100)
        self.vol.setValue(90)
        self.vol.setFixedWidth(80)
        for w in (self.prev_btn, self.play_btn, self.next_btn, self.name):
            lay.addWidget(w)
        for b in (self.prev_btn, self.play_btn, self.next_btn):
            b.setFocusPolicy(Qt.NoFocus)
        lay.addWidget(self.wave, 1)
        for w in (self.time, self.rate, QLabel(pixmap=icon("volume").pixmap(16, 16)), self.vol):
            lay.addWidget(w)

        self.play_btn.clicked.connect(self.toggle)
        self.prev_btn.clicked.connect(lambda: self.step(-1))
        self.next_btn.clicked.connect(lambda: self.step(1))
        self.wave.seek.connect(self._seek_frac)
        self.rate.currentIndexChanged.connect(lambda: self.player.setPlaybackRate(self.rate.currentData()))
        self.vol.valueChanged.connect(lambda v: self.audio.setVolume(v / 100) if self.audio else None)
        self.player.positionChanged.connect(self._pos)
        self.player.durationChanged.connect(self._pos)
        self.player.playbackStateChanged.connect(self._state)
        self.player.mediaStatusChanged.connect(self._status)
        self._update_nav()

    def install_shortcuts(self, window) -> None:
        for key, fn in (("Ctrl+Space", self.toggle), ("Ctrl+Left", lambda: self.skip(-5000)),
                        ("Ctrl+Right", lambda: self.skip(5000))):
            QShortcut(QKeySequence(key), window, activated=fn)
        self._space = _SpaceToggle(window, self.toggle)
        QApplication.instance().installEventFilter(self._space)

    # ------------------------------------------------------------------ API
    def play_files(self, paths: list[str], start: int = 0) -> None:
        self.playlist = [p for p in paths if Path(p).exists()]
        if not self.playlist:
            self.name.setText("File not found")
            return
        self._load(min(start, len(self.playlist) - 1))
        self.player.play()

    def current_path(self) -> str:
        return self.playlist[self.index] if 0 <= self.index < len(self.playlist) else ""

    def is_playing(self) -> bool:
        return self.player.playbackState() == QMediaPlayer.PlayingState

    def toggle(self) -> None:
        if not self.playlist:
            return
        if self.is_playing():
            self.player.pause()
        else:
            self.player.play()

    def stop(self) -> None:
        self.player.stop()

    def step(self, d: int) -> None:
        i = self.index + d
        if 0 <= i < len(self.playlist):
            self._load(i)
            self.player.play()

    def skip(self, ms: int) -> None:
        self.player.setPosition(max(0, self.player.position() + ms))

    # ------------------------------------------------------------------ internals
    def _load(self, i: int) -> None:
        self.index = i
        path = self.playlist[i]
        self.player.setSource(QUrl.fromLocalFile(path))
        self.player.setPlaybackRate(self.rate.currentData())
        suffix = f"  ({i + 1}/{len(self.playlist)})" if len(self.playlist) > 1 else ""
        self.name.setText(Path(path).name + suffix)
        self.name.setToolTip(path)
        self.wave.load(path)
        self._update_nav()

    def _update_nav(self):
        self.prev_btn.setEnabled(self.index > 0)
        self.next_btn.setEnabled(0 <= self.index < len(self.playlist) - 1)

    def _seek_frac(self, f: float) -> None:
        if self.player.duration() > 0:
            self.player.setPosition(int(f * self.player.duration()))

    def _pos(self, *_):
        d, p = self.player.duration(), self.player.position()
        self.time.setText(f"{fmt_time(p)} / {fmt_time(d)}")
        self.wave.set_progress(p / d if d else 0)

    def _state(self, st):
        playing = st == QMediaPlayer.PlayingState
        self.play_btn.setIcon(icon("pause" if playing else "play", "#0e1014"))
        self.playing_changed.emit(self.current_path(), playing)

    def _status(self, st):
        if st == QMediaPlayer.EndOfMedia and self.index < len(self.playlist) - 1:
            self.step(1)
