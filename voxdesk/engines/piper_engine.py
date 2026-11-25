"""Piper (piper-tts, GPL-3.0). https://github.com/OHF-Voice/piper1-gpl

Install: pip install piper-tts
Voices are .onnx + .onnx.json pairs in the Piper voice folder (Settings).
Download from inside the app (Voices ▸ Get Piper voices) or with:
    python -m piper.download_voices no_NO-talesyntese-medium --data-dir ~/.local/share/voxdesk/piper-voices
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from .base import Engine, Voice

SUGGESTED = [
    "en_US-lessac-medium", "en_US-amy-medium", "en_US-ryan-high", "en_GB-alan-medium",
    "en_GB-jenny_dioco-medium", "no_NO-talesyntese-medium", "de_DE-thorsten-high",
    "sv_SE-nst-medium", "da_DK-talesyntese-medium", "fr_FR-siwis-medium", "es_ES-davefx-medium",
]


class PiperEngine(Engine):
    id = "piper"
    name = "Piper"
    license = "GPL-3.0 (voices vary)"
    note = "Very fast on CPU, many languages including Norwegian. Robotic-ish compared to Kokoro."

    @classmethod
    def is_available(cls):
        if cls._has("piper"):
            return True, ""
        return False, "pip install piper-tts"

    @classmethod
    def voice_dir(cls, settings) -> Path:
        return Path(settings.get("piper_voice_dir", "")).expanduser()

    @classmethod
    def list_voices(cls, settings):
        d = cls.voice_dir(settings)
        out = []
        if d.is_dir():
            for onnx in sorted(d.rglob("*.onnx")):
                lang = ""
                try:
                    cfg = json.loads(Path(str(onnx) + ".json").read_text("utf-8"))
                    lang = cfg.get("language", {}).get("code", "") or cfg.get("espeak", {}).get("voice", "")
                except (OSError, ValueError):
                    pass
                out.append(Voice(onnx.stem, onnx.stem, lang))
        return out

    def __init__(self, device, settings):
        super().__init__(device, settings)
        self._voices: dict = {}
        self.sample_rate = 22050

    def _load(self, voice: str):
        if voice not in self._voices:
            from piper import PiperVoice
            matches = list(self.voice_dir(self.settings).rglob(f"{voice}.onnx"))
            if not matches:
                raise FileNotFoundError(f"Piper voice '{voice}' not found in {self.voice_dir(self.settings)}")
            try:
                v = PiperVoice.load(str(matches[0]), use_cuda=self.device == "cuda")
            except TypeError:
                v = PiperVoice.load(str(matches[0]))
            self._voices = {voice: v}  # keep one voice loaded
        return self._voices[voice]

    def synth(self, text, voice, speed=1.0, expressiveness=0.5, cfg=0.5):
        v = self._load(voice)
        sr = int(v.config.sample_rate)
        length_scale = 1.0 / max(speed, 0.2)
        parts = []
        try:  # piper-tts >= 1.3
            from piper import SynthesisConfig
            for ch in v.synthesize(text, syn_config=SynthesisConfig(length_scale=length_scale)):
                parts.append(np.asarray(ch.audio_float_array, dtype=np.float32))
                sr = getattr(ch, "sample_rate", sr)
        except ImportError:  # piper-tts 1.2
            for raw in v.synthesize_stream_raw(text, length_scale=length_scale):
                parts.append(np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0)
        self.sample_rate = sr
        return np.concatenate(parts) if parts else np.zeros(1, np.float32)
