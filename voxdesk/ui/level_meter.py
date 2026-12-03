"""Horizontal input level meter: green/yellow/red bar, peak hold, dB scale."""
from __future__ import annotations

import time

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QSizePolicy, QWidget

from .theme import T

FLOOR_DB = -60.0


def db_frac(db: float) -> float:
    return max(0.0, min(1.0, (db - FLOOR_DB) / -FLOOR_DB))


class LevelMeter(QWidget):
    """Call set_level(rms_db, peak_db) ~10–30×/s. Shows the speech target zone (-30…-6 dB)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.rms_db = self.peak_db = FLOOR_DB
        self.hold_db, self._hold_t = FLOOR_DB, 0.0
        self.active = True
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setFixedHeight(30)

    def sizeHint(self):
        return QSize(300, 30)

    def set_level(self, rms_db: float, peak_db: float) -> None:
        # fast attack, slower release so the bar doesn't flicker
        self.rms_db = rms_db if rms_db > self.rms_db else max(rms_db, self.rms_db - 2.5)
        self.peak_db = peak_db
        now = time.monotonic()
        if peak_db >= self.hold_db or now - self._hold_t > 1.5:
            self.hold_db, self._hold_t = peak_db, now
        self.update()

    def reset(self) -> None:
        self.rms_db = self.peak_db = self.hold_db = FLOOR_DB
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height() - 10
        bar = QRectF(0, 0, w, h)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(T["panel2"]))
        p.drawRoundedRect(bar, 3, 3)
        # target zone for speech peaks
        z0, z1 = db_frac(-30) * w, db_frac(-6) * w
        p.setBrush(QColor(T["line"]))
        p.drawRect(QRectF(z0, 0, z1 - z0, h))
        if self.active:
            f = db_frac(self.rms_db)
            for lo, hi, col in ((FLOOR_DB, -18, T["ok"]), (-18, -6, T["warn"]), (-6, 0, T["bad"])):
                a, b = db_frac(lo) * w, min(db_frac(hi), f) * w
                if b > a:
                    p.setBrush(QColor(col))
                    p.drawRect(QRectF(a, 2, b - a, h - 4))
            if self.hold_db > FLOOR_DB:
                x = db_frac(self.hold_db) * w
                p.setBrush(QColor(T["bad"] if self.hold_db > -1 else T["text"]))
                p.drawRect(QRectF(max(0, x - 2), 0, 2, h))
        # scale
        p.setPen(QColor(T["faint"]))
        f = p.font()
        f.setPointSizeF(7)
        p.setFont(f)
        for db in (-60, -48, -36, -24, -12, -6, 0):
            x = db_frac(db) * (w - 1)
            p.drawLine(int(x), h, int(x), h + 2)
            label = f"{db}"
            tw = p.fontMetrics().horizontalAdvance(label)
            p.drawText(int(min(max(0, x - tw / 2), w - tw)), self.height(), label)
