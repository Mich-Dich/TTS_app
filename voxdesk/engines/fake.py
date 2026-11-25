"""Test engine: produces speech-like tones with no model. Always available."""
from __future__ import annotations

import zlib

import numpy as np

from .base import Engine, Voice


class FakeEngine(Engine):
    id = "fake"
    name = "Test tones (no model)"
    license = "MIT"
    note = "Beeps instead of speech. For testing the app without any model installed."
    supports_expressiveness = True

    @classmethod
    def list_voices(cls, settings):
        return [Voice("low", "Low", "test"), Voice("high", "High", "test")]

    def __init__(self, device, settings):
        super().__init__(device, settings)
        self.sample_rate = 24000

    def synth(self, text, voice, speed=1.0, expressiveness=0.5, cfg=0.5):
        sr = self.sample_rate
        base = 140.0 if voice == "low" else 220.0
        parts = []
        for w in text.split():
            dur = (0.12 + 0.035 * len(w)) / max(speed, 0.2)
            t = np.arange(int(sr * dur)) / sr
            f = base * (1 + (zlib.crc32(w.encode()) % 7) / 20 * (0.5 + expressiveness))
            env = np.sin(np.pi * t / dur) ** 2
            parts.append(0.25 * env * np.sin(2 * np.pi * f * t))
            parts.append(np.zeros(int(sr * 0.05 / max(speed, 0.2))))
        return np.concatenate(parts).astype(np.float32) if parts else np.zeros(1, np.float32)
