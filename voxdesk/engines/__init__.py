"""Engine registry. Add a new engine by subclassing Engine and listing it here."""
from __future__ import annotations

from .base import Engine, Voice
from .chatterbox_engine import ChatterboxEngine
from .fake import FakeEngine
from .kokoro_engine import KokoroEngine
from .piper_engine import PiperEngine

ENGINES: dict[str, type[Engine]] = {
    e.id: e for e in (KokoroEngine, PiperEngine, ChatterboxEngine, FakeEngine)
}


def get_engine_class(engine_id: str) -> type[Engine]:
    return ENGINES.get(engine_id, FakeEngine)


def detect_device(pref: str = "auto") -> tuple[str, str]:
    """Return (device, human description). Imports torch only if installed."""
    if pref == "cpu":
        return "cpu", "CPU (forced)"
    try:
        import torch
        if torch.cuda.is_available():
            name = torch.cuda.get_device_name(0)
            mem = torch.cuda.get_device_properties(0).total_memory / 2**30
            return "cuda", f"CUDA · {name} ({mem:.0f} GB)"
    except Exception:
        pass
    return "cpu", "CPU"


__all__ = ["Engine", "Voice", "ENGINES", "get_engine_class", "detect_device"]
