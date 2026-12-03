"""Split sections into engine-sized chunks with resolved voice/speed/tone.

Chunks never cross paragraph boundaries, so paragraph pauses are exact
silences inserted at assembly time (and changing a pause never forces
re-synthesis).
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import asdict, dataclass

from .code import speakable_code
from .parse import Section
from .tone import get_tone

ABBREV = {
    "mr", "mrs", "ms", "dr", "prof", "sr", "jr", "st", "vs", "etc", "e.g", "i.e", "fig", "no",
    "vol", "ch", "approx", "dept", "est", "inc", "ltd", "co", "mt", "jan", "feb", "mar", "apr",
    "jun", "jul", "aug", "sep", "sept", "oct", "nov", "dec", "nr", "bl.a", "f.eks", "ca", "osv",
    "z.b", "bzw", "usw", "ggf", "dvs", "mfl",
}
_SENT_END = re.compile(r"[.!?…]+[\"'”’»)\]]*(?=\s+|$)")


def split_sentences(text: str) -> list[str]:
    out, start = [], 0
    for m in _SENT_END.finditer(text):
        end = m.end()
        before = text[start:m.start() + 1]
        word = re.search(r"(\S+)$", text[:m.start()])
        w = (word.group(1) if word else "").lower().rstrip(".")
        nxt = text[end:end + 3].lstrip()
        if m.group(0).startswith(".") and (w in ABBREV or (len(w) == 1 and w.isalpha())):
            continue  # abbreviation or initial
        if nxt and nxt[0].islower():
            continue  # "e.g. this" / mid-sentence ellipsis
        s = text[start:end].strip()
        if s:
            out.append(s)
        start = end
        del before
    tail = text[start:].strip()
    if tail:
        out.append(tail)
    return out


def _split_long(s: str, max_chars: int) -> list[str]:
    if len(s) <= max_chars:
        return [s]
    parts: list[str] = []
    # try clause boundaries first
    pieces = re.split(r"(?<=[;:,—–])\s+", s)
    cur = ""
    for p in pieces:
        if len(p) > max_chars:
            if cur:
                parts.append(cur)
                cur = ""
            words, w_cur = p.split(" "), ""
            for w in words:
                if len(w_cur) + len(w) + 1 > max_chars and w_cur:
                    parts.append(w_cur)
                    w_cur = w
                else:
                    w_cur = f"{w_cur} {w}".strip()
            if w_cur:
                parts.append(w_cur)
            continue
        if len(cur) + len(p) + 1 > max_chars and cur:
            parts.append(cur)
            cur = p
        else:
            cur = f"{cur} {p}".strip()
    if cur:
        parts.append(cur)
    return parts


def pack(text: str, max_chars: int) -> list[str]:
    """Group sentences into chunks of at most max_chars (soft for single long words)."""
    chunks, cur = [], ""
    for sent in split_sentences(text):
        for piece in _split_long(sent, max_chars):
            if cur and len(cur) + 1 + len(piece) > max_chars:
                chunks.append(cur)
                cur = piece
            else:
                cur = f"{cur} {piece}".strip()
    if cur:
        chunks.append(cur)
    return chunks


@dataclass
class Chunk:
    idx: int
    section: int
    text: str
    voice: str
    speed: float
    tone: str
    expressiveness: float
    cfg: float
    pause_after_ms: int

    def cache_key(self, engine_id: str) -> str:
        h = hashlib.sha1()
        h.update(f"{engine_id}|{self.voice}|{self.speed:.3f}|{self.expressiveness:.2f}|{self.cfg:.2f}|".encode())
        h.update(self.text.encode("utf-8"))
        return h.hexdigest()

    def to_dict(self) -> dict:
        return asdict(self)


def resolve_section_settings(section: Section, base: dict, override: dict | None) -> dict:
    """base (inspector) < inline directives < GUI per-section override."""
    eff = {"voice": base["voice"], "tone": base.get("tone", "neutral"), "speed": None, "skip": False}
    for src in (section.directives, override or {}):
        for k in ("voice", "tone", "speed", "skip"):
            if src.get(k) not in (None, ""):
                eff[k] = src[k]
    tone = get_tone(eff["tone"])
    # explicit speed wins over tone pacing; otherwise base speed x tone multiplier
    speed = float(eff["speed"]) if eff["speed"] else float(base.get("speed", 1.0)) * tone.speed
    return {"voice": eff["voice"], "tone": eff["tone"], "speed": round(speed, 3),
            "skip": bool(eff["skip"]), "tone_obj": tone}


def apply_pronunciation(text: str, pairs: list[tuple[str, str]]) -> str:
    for word, say in pairs:
        text = re.sub(rf"(?<!\w){re.escape(word)}(?!\w)", say, text)
    return text


def build_chunks(sections: list[Section], base: dict, overrides: dict | None = None,
                 pronunciation: list[tuple[str, str]] | None = None) -> list[Chunk]:
    overrides = {int(k): v for k, v in (overrides or {}).items()}
    max_chars = int(base.get("max_chars", 320))
    para_pause = int(base.get("paragraph_pause_ms", 450))
    head_pause = int(base.get("heading_pause_ms", 900))
    chunks: list[Chunk] = []
    for sec in sections:
        r = resolve_section_settings(sec, base, overrides.get(sec.index))
        if r["skip"]:
            continue
        tone = r["tone_obj"]
        for block in sec.blocks:
            if block.kind == "pause":
                if chunks:
                    chunks[-1].pause_after_ms += block.pause_ms
                continue
            text = speakable_code(apply_pronunciation(block.text, pronunciation or []))
            pieces = pack(text, max_chars)
            for j, piece in enumerate(pieces):
                last = j == len(pieces) - 1
                if not last:
                    pause = 0
                elif block.kind == "heading":
                    pause = int(head_pause * tone.pause)
                elif block.kind == "item":
                    pause = int(para_pause * 0.6 * tone.pause)
                else:
                    pause = int(para_pause * tone.pause)
                chunks.append(Chunk(len(chunks), sec.index, piece, r["voice"], r["speed"], r["tone"],
                                    tone.expressiveness, tone.cfg, pause))
    return chunks


def estimate_seconds(words: int, speed: float = 1.0) -> float:
    return words / (155.0 * max(speed, 0.1)) * 60.0
