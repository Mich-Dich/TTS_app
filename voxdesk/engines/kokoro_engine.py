"""Kokoro-82M (Apache-2.0). https://github.com/hexgrad/kokoro

Install: pip install "kokoro>=0.9.4" ; for non-English voices also `sudo apt install espeak-ng`.
Model weights (~330 MB) download from Hugging Face on first use, then work offline.
Voice blending: pick several voices separated by commas, e.g. "af_heart,af_bella".
"""
from __future__ import annotations

import numpy as np

from .base import Engine, Voice

REPO = "hexgrad/Kokoro-82M"
LANGS = {"a": "en-US", "b": "en-GB", "e": "es", "f": "fr", "h": "hi", "i": "it",
         "j": "ja", "p": "pt-BR", "z": "zh"}

_VOICES = """
af_heart af_alloy af_aoede af_bella af_jessica af_kore af_nicole af_nova af_river af_sarah af_sky
am_adam am_echo am_eric am_fenrir am_liam am_michael am_onyx am_puck am_santa
bf_alice bf_emma bf_isabella bf_lily bm_daniel bm_fable bm_george bm_lewis
ef_dora em_alex em_santa ff_siwis hf_alpha hf_beta hm_omega hm_psi
if_sara im_nicola jf_alpha jf_gongitsune jf_nezumi jf_tebukuro jm_kumo
pf_dora pm_alex pm_santa zf_xiaobei zf_xiaoni zf_xiaoxiao zf_xiaoyi zm_yunjian zm_yunxi zm_yunxia zm_yunyang
""".split()


class KokoroEngine(Engine):
    id = "kokoro"
    name = "Kokoro-82M"
    license = "Apache-2.0"
    supports_voice_blend = True
    note = "Natural and fast. Runs well on CPU. Blend voices with commas: af_heart,af_bella"

    @classmethod
    def is_available(cls):
        if cls._has("kokoro"):
            return True, ""
        return False, 'pip install "kokoro>=0.9.4"'

    @classmethod
    def list_voices(cls, settings):
        out = []
        for v in _VOICES:
            lang = LANGS.get(v[0], "?")
            gender = {"f": "female", "m": "male"}.get(v[1], "")
            out.append(Voice(v, v, lang, gender))
        return out

    def __init__(self, device, settings):
        super().__init__(device, settings)
        from kokoro import KModel  # heavy: torch
        self._model = KModel(repo_id=REPO).to(device).eval()
        self._pipes: dict = {}
        self.sample_rate = 24000

    def _pipe(self, lang_code: str):
        if lang_code not in self._pipes:
            from kokoro import KPipeline
            self._pipes[lang_code] = KPipeline(lang_code=lang_code, repo_id=REPO, model=self._model)
        return self._pipes[lang_code]

    def synth(self, text, voice, speed=1.0, expressiveness=0.5, cfg=0.5):
        first = voice.split(",")[0].strip()
        pipe = self._pipe(first[0] if first and first[0] in LANGS else "a")
        audio = []
        for res in pipe(text, voice=voice, speed=speed, split_pattern=None):
            a = getattr(res, "audio", None)
            if a is None:
                try:
                    a = list(res)[2]
                except Exception:
                    a = None
            if a is None:
                continue
            a = a.detach().cpu().numpy() if hasattr(a, "detach") else np.asarray(a)
            audio.append(a.astype(np.float32).reshape(-1))
        return np.concatenate(audio) if audio else np.zeros(1, np.float32)
