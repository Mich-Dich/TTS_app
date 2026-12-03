"""Waveform widget with async peak loading and click-to-seek."""
from __future__ import annotations

from pathlib import Path

import numpy as np
from PySide6.QtCore import QObject, QRunnable, QSize, Qt, QThreadPool, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QSizePolicy, QWidget

from ..audio.assemble import compute_peaks
from .theme import T

_PEAK_CACHE: dict[tuple[str, float], np.ndarray] = {}


class _Sig(QObject):
    done = Signal(str, object)


class _PeakJob(QRunnable):
    def __init__(self, path: str, n: int, sig: _Sig):
        super().__init__()
        self.path, self.n, self.sig = path, n, sig

    def run(self):
        try:
            peaks = compute_peaks(self.path, self.n)
        except Exception:
            peaks = np.zeros(self.n, np.float32)
        try:
            self.sig.done.emit(self.path, peaks)
        except RuntimeError:
            pass   # widget closed while the peaks were computed


class Waveform(QWidget):
    seek = Signal(float)   # fraction 0..1

    def __init__(self, parent=None, bars: int = 160, height: int = 28):
        super().__init__(parent)
        self.bars = bars
        self._h = height
        self.peaks: np.ndarray | None = None
        self.progress = 0.0
        self.path = ""
        self._sig = _Sig()
        self._sig.done.connect(self._loaded)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setMinimumWidth(60)
        self.setCursor(Qt.PointingHandCursor)

    def sizeHint(self):
        return QSize(300, self._h)

    def minimumSizeHint(self):
        return QSize(60, self._h)

    def load(self, path: str) -> None:
        self.path = path
        self.progress = 0.0
        try:
            key = (path, Path(path).stat().st_mtime)
        except OSError:
            self.peaks = None
            self.update()
            return
        if key in _PEAK_CACHE:
            self.peaks = _PEAK_CACHE[key]
            self.update()
            return
        self.peaks = None
        self.update()
        QThreadPool.globalInstance().start(_PeakJob(path, 600, self._sig))

    def _loaded(self, path, peaks):
        try:
            _PEAK_CACHE[(path, Path(path).stat().st_mtime)] = peaks
        except OSError:
            pass
        if path == self.path:
            self.peaks = peaks
            self.update()

    def set_progress(self, frac: float) -> None:
        frac = max(0.0, min(1.0, frac))
        if abs(frac - self.progress) > 0.001:
            self.progress = frac
            self.update()

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton and self.width() > 0:
            self.seek.emit(max(0.0, min(1.0, e.position().x() / self.width())))

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        n = max(8, min(self.bars, w // 3))
        gap = 2
        bw = max(1.0, (w - gap * (n - 1)) / n)
        played, rest = QColor(T["accent"]), QColor("#6b5532")
        if self.peaks is None or not len(self.peaks):
            vals = np.full(n, 0.12)
            rest = QColor(T["line2"])
        else:
            src = self.peaks
            idx = np.linspace(0, len(src), n + 1).astype(int)
            vals = np.array([src[a:max(a + 1, b)].max() for a, b in zip(idx[:-1], idx[1:])])
            vals = 0.12 + 0.88 * np.sqrt(vals)
        p.setPen(Qt.NoPen)
        for i, v in enumerate(vals):
            x = i * (bw + gap)
            bh = max(2.0, v * h)
            p.setBrush(played if (i + 0.5) / n <= self.progress else rest)
            p.drawRoundedRect(int(x), int((h - bh) / 2), max(1, int(bw)), int(bh), 1, 1)
        p.end()
