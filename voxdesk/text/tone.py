"""Tone presets and inline directives.

A tone changes pacing for every engine (speed and pauses) and, for engines
that support it (Chatterbox), expressiveness as well.

Directive syntax, on a line of its own:

    <!-- tts: tone=calm voice=bf_emma speed=0.9 -->     (Markdown, invisible when rendered)
    [[tts: tone=excited]]                                (plain text or Markdown)
    [[tts: pause=2s]]                                    insert a pause
    [[tts: skip]]  ... [[tts: reset]]                    skip a section / back to defaults
    [[tts: global voice=am_adam]]                        applies to the whole document

A directive directly above a heading applies to that heading's section
(and its sub-sections). Elsewhere it applies from that point until the next
heading of the same or higher level.
"""
from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Tone:
    label: str
    speed: float = 1.0        # multiplier on base speed
    pause: float = 1.0        # multiplier on paragraph/heading pauses
    expressiveness: float = 0.5   # 0..1 (Chatterbox "exaggeration")
    cfg: float = 0.5          # Chatterbox cfg_weight (lower = slower, more deliberate)


TONES: dict[str, Tone] = {
    "neutral":  Tone("Neutral"),
    "calm":     Tone("Calm", 0.92, 1.25, 0.35, 0.5),
    "warm":     Tone("Warm", 0.96, 1.10, 0.55, 0.5),
    "serious":  Tone("Serious", 0.95, 1.15, 0.40, 0.55),
    "excited":  Tone("Excited", 1.08, 0.80, 0.80, 0.4),
    "dramatic": Tone("Dramatic", 0.90, 1.40, 0.75, 0.3),
    "urgent":   Tone("Urgent", 1.12, 0.70, 0.65, 0.45),
    "soft":     Tone("Soft", 0.94, 1.20, 0.30, 0.5),
}


def get_tone(name: str | None) -> Tone:
    return TONES.get((name or "neutral").lower(), TONES["neutral"])


_DIRECTIVE_RES = [
    re.compile(r"^\s*<!--\s*tts\s*:\s*(.*?)\s*-->\s*$", re.I),
    re.compile(r"^\s*\[\[\s*tts\s*:\s*(.*?)\s*\]\]\s*$", re.I),
]
_KV = re.compile(r"""(\w+)\s*(?:=\s*("[^"]*"|'[^']*'|[^\s]+))?""")


def parse_duration_ms(v: str) -> int:
    v = v.strip().lower()
    m = re.fullmatch(r"([\d.]+)\s*(ms|s)?", v)
    if not m:
        return 0
    n = float(m.group(1))
    return int(n if m.group(2) == "ms" else n * 1000) if m.group(2) else int(n * 1000 if n < 30 else n)


def match_directive(line: str) -> dict | None:
    """Return a dict of directive keys if the line is a tts directive, else None."""
    for rx in _DIRECTIVE_RES:
        m = rx.match(line)
        if m:
            out: dict = {}
            for key, val in _KV.findall(m.group(1)):
                key = key.lower()
                val = val.strip("\"'") if val else ""
                if key in ("skip", "reset", "global") and not val:
                    out[key] = True
                elif key == "skip":
                    out[key] = val.lower() not in ("0", "false", "no", "off")
                elif key == "speed":
                    try:
                        out[key] = max(0.3, min(3.0, float(val)))
                    except ValueError:
                        pass
                elif key == "pause":
                    out[key] = parse_duration_ms(val)
                elif key in ("voice", "tone"):
                    if val:
                        out[key] = val
            return out
    return None
