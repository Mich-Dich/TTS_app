"""Chatterbox (Resemble AI, MIT). https://github.com/resemble-ai/chatterbox

Install: bash install_chatterbox.sh   (NVIDIA GPU strongly recommended; CPU works but is slow)
Voices: "default" or any reference clip (.wav/.flac/.mp3, 5-20 s of clean speech) placed in the
voice reference folder (Settings). Tone presets drive exaggeration and cfg_weight, so this is
the engine where "calm" vs "dramatic" changes the delivery itself, not only the pacing.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np

from .base import Engine, Voice

AUDIO_EXT = (".wav", ".flac", ".mp3", ".ogg")


class ChatterboxEngine(Engine):
    id = "chatterbox"
    name = "Chatterbox"
    license = "MIT"
    supports_speed = False
    supports_expressiveness = True
    cpu_friendly = False
    note = "Expressive, clones a voice from a short clip. Tone changes delivery. Speed is not supported."

    @classmethod
    def is_available(cls):
        if cls._has("chatterbox"):
            return True, ""
        return False, "bash install_chatterbox.sh   (in the Voxdesk folder)"

    @classmethod
    def ref_dir(cls, settings) -> Path:
        return Path(settings.get("chatterbox_ref_dir", "")).expanduser()

    @classmethod
    def list_voices(cls, settings):
        out = [Voice("default", "Default voice", "en")]
        d = cls.ref_dir(settings)
        if d.is_dir():
            for f in sorted(d.iterdir()):
                if f.suffix.lower() in AUDIO_EXT:
                    out.append(Voice(f.name, f.stem, "clone"))
        return out

    def __init__(self, device, settings):
        super().__init__(device, settings)
        from chatterbox.tts import ChatterboxTTS
        self._model = ChatterboxTTS.from_pretrained(device=device)
        self.sample_rate = int(self._model.sr)

    def synth(self, text, voice, speed=1.0, expressiveness=0.5, cfg=0.5):
        ref = None
        if voice and voice != "default":
            p = self.ref_dir(self.settings) / voice
            if p.exists():
                ref = str(p)
        wav = self._model.generate(text, audio_prompt_path=ref,
                                   exaggeration=float(expressiveness), cfg_weight=float(cfg))
        a = wav.detach().cpu().numpy() if hasattr(wav, "detach") else np.asarray(wav)
        return a.astype(np.float32).reshape(-1)
