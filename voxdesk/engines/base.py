"""Engine plugin interface.

Metadata methods (is_available, list_voices) must be cheap and must not import
heavy libraries: they run in the GUI process. Only __init__/synth run in the
worker process and may import torch etc.
"""
from __future__ import annotations

import importlib.util
from dataclasses import dataclass

import numpy as np


@dataclass
class Voice:
    id: str
    name: str
    lang: str = ""
    gender: str = ""

    def label(self) -> str:
        bits = [b for b in (self.lang, self.gender) if b]
        return f"{self.name} ({', '.join(bits)})" if bits else self.name


class Engine:
    id = "base"
    name = "Base"
    license = ""
    supports_speed = True
    supports_expressiveness = False
    supports_voice_blend = False
    cpu_friendly = True
    note = ""

    # ---- cheap, GUI side
    @classmethod
    def is_available(cls) -> tuple[bool, str]:
        return True, ""

    @classmethod
    def list_voices(cls, settings: dict) -> list[Voice]:
        return []

    @staticmethod
    def _has(module: str) -> bool:
        try:
            return importlib.util.find_spec(module) is not None
        except (ImportError, ValueError):
            return False

    # ---- worker side
    def __init__(self, device: str, settings: dict):
        self.device = device
        self.settings = settings
        self.sample_rate = 24000

    def model_id(self) -> str:
        """Part of the chunk cache key; change it when the model changes."""
        return self.id

    def synth(self, text: str, voice: str, speed: float = 1.0,
              expressiveness: float = 0.5, cfg: float = 0.5) -> np.ndarray:
        raise NotImplementedError

    def close(self) -> None:
        pass
