"""Turn Markdown or plain text into speakable sections and blocks.

Line-based and streaming-friendly: a 5 MB book parses in well under a second.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .tone import match_directive

# ----------------------------------------------------------------------------- data


@dataclass
class Block:
    text: str
    kind: str            # heading | para | item | quote | pause
    pause_ms: int = 0    # only for kind == "pause"


@dataclass
class Section:
    index: int
    title: str
    level: int           # 0 = preamble / untitled, 1..6 = heading level
    blocks: list[Block] = field(default_factory=list)
    directives: dict = field(default_factory=dict)   # effective (inherited + own)
    cont: bool = False   # continuation of the previous section (mid-section directive)

    @property
    def words(self) -> int:
        return sum(len(b.text.split()) for b in self.blocks if b.kind != "pause")


@dataclass
class ParseOptions:
    read_code: bool = False
    read_tables: bool = False
    plain_chapter_detect: bool = True


def detect_format(text: str, filename: str | None = None) -> str:
    if filename:
        low = filename.lower()
        if low.endswith((".md", ".markdown", ".mdown", ".mkd")):
            return "markdown"
        if low.endswith(".txt"):
            return "plain"
    sample = text[:20000]
    score = 0
    score += 3 * len(re.findall(r"^#{1,6}\s+\S", sample, re.M))
    score += len(re.findall(r"\*\*[^*\n]+\*\*", sample))
    score += len(re.findall(r"\[[^\]\n]+\]\([^)\s]+\)", sample))
    score += 2 * len(re.findall(r"^```", sample, re.M))
    score += len(re.findall(r"^\s*[-*+]\s+\S", sample, re.M)) // 3
    return "markdown" if score >= 3 else "plain"


# ----------------------------------------------------------------------------- inline cleanup

_IMG = re.compile(r"!\[([^\]]*)\]\([^)]*\)")
_LINK = re.compile(r"\[([^\]]+)\]\((?:[^()]|\([^)]*\))*\)")
_REFLINK = re.compile(r"\[([^\]]+)\]\[[^\]]*\]")
_AUTOLINK = re.compile(r"<(?:https?|mailto|ftp):[^>]+>")
_URL = re.compile(r"\bhttps?://\S+")
_FOOTREF = re.compile(r"\[\^[^\]]+\]")
# an HTML tag; "<" glued to a word is a generic (std::option<test>), not a tag
_HTML = re.compile(r"</[A-Za-z][^>]*>|(?<![\w:])<[A-Za-z][^>]*>")
_COMMENT = re.compile(r"<!--.*?-->", re.S)
_CODE = re.compile(r"`+([^`]+)`+")
_BOLD = re.compile(r"(\*\*|__)(?=\S)(.+?)(?<=\S)\1")
_ITAL = re.compile(r"(?<![\w*])([*_])(?=\S)(.+?)(?<=\S)\1(?![\w*])")
_STRIKE = re.compile(r"~~(.+?)~~")
_ESC = re.compile(r"\\([\\`*_{}\[\]()#+\-.!|>~])")
_WS = re.compile(r"\s+")


def clean_inline(s: str) -> str:
    s = _COMMENT.sub("", s)
    s = _IMG.sub(lambda m: m.group(1), s)
    s = _LINK.sub(lambda m: m.group(1), s)
    s = _REFLINK.sub(lambda m: m.group(1), s)
    s = _AUTOLINK.sub("", s)
    s = _URL.sub("", s)
    s = _FOOTREF.sub("", s)
    s = _HTML.sub("", s)
    s = _CODE.sub(lambda m: m.group(1), s)
    for _ in range(2):
        s = _BOLD.sub(lambda m: m.group(2), s)
        s = _ITAL.sub(lambda m: m.group(2), s)
    s = _STRIKE.sub(lambda m: m.group(1), s)
    s = _ESC.sub(lambda m: m.group(1), s)
    return _WS.sub(" ", s).strip()


def clean_plain(s: str) -> str:
    return _WS.sub(" ", s).strip()


def _ensure_stop(s: str) -> str:
    """Headings and list items get a full stop so engines pause naturally."""
    s = s.rstrip()
    if s and s[-1] not in ".!?…:;\"'”’)]":
        s += "."
    return s


# ----------------------------------------------------------------------------- builder


class _Builder:
    def __init__(self):
        self.sections: list[Section] = [Section(0, "Start", 0)]
        # directive scopes: list of (level, dict); level 0 = document scope
        self.scopes: list[tuple[int, dict]] = [(0, {})]
        self.pending: dict | None = None     # directive waiting for next heading

    @property
    def cur(self) -> Section:
        return self.sections[-1]

    def _effective(self) -> dict:
        eff: dict = {}
        for _, d in self.scopes:
            if d.get("reset"):
                eff = {}
            eff.update({k: v for k, v in d.items() if k != "reset"})
        return eff

    def directive(self, d: dict) -> None:
        if "pause" in d:
            self.add(Block("", "pause", d.pop("pause")))
        if d.pop("global", False):
            self.flush_pending()
            self.scopes[0][1].update(d)
            if not self.cur.blocks:
                self.cur.directives = self._effective()
            return
        if not d:
            return
        # Hold it: if a heading follows before any content, it belongs to that heading.
        self.flush_pending()
        self.pending = d

    def flush_pending(self) -> None:
        if self.pending is None:
            return
        d, self.pending = self.pending, None
        self.scopes.append((self.cur.level, d))
        if self.cur.blocks:
            # mid-section directive: continue in a new section so settings stay exact
            self._new_section(self.cur.title, self.cur.level, cont=True)
        else:
            self.cur.directives = self._effective()

    def heading(self, title: str, level: int) -> None:
        own, self.pending = self.pending, None
        # close scopes at this level or deeper (document scope 0 always stays)
        self.scopes = [(lv, d) for lv, d in self.scopes if lv == 0 or lv < level]
        if own:
            self.scopes.append((level, own))
        self._new_section(title, level)
        self.cur.blocks.append(Block(_ensure_stop(title), "heading"))

    def _new_section(self, title: str, level: int, cont: bool = False) -> None:
        self.sections.append(Section(len(self.sections), title, level, [], self._effective(), cont))

    def add(self, block: Block) -> None:
        if self.pending is not None and block.kind != "pause":
            self.flush_pending()
        if block.kind != "pause" and not block.text:
            return
        self.cur.blocks.append(block)

    def finish(self) -> list[Section]:
        self.flush_pending()
        secs = [s for s in self.sections if s.blocks]
        for i, s in enumerate(secs):
            s.index = i
        return secs


# ----------------------------------------------------------------------------- markdown

_ATX = re.compile(r"^\s{0,3}(#{1,6})\s+(.*?)\s*#*\s*$")
_SETEXT = re.compile(r"^\s{0,3}(=+|-+)\s*$")
_FENCE = re.compile(r"^\s{0,3}(```+|~~~+)")
_HR = re.compile(r"^\s{0,3}([-*_])(\s*\1){2,}\s*$")
_LIST = re.compile(r"^\s*(?:[-*+]|\d{1,3}[.)])\s+(?:\[[ xX]\]\s+)?(.*)$")
_QUOTE = re.compile(r"^\s{0,3}>\s?(.*)$")
_TABLE_SEP = re.compile(r"^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$")
_FOOTDEF = re.compile(r"^\s{0,3}\[\^[^\]]+\]:")
_LINKDEF = re.compile(r"^\s{0,3}\[[^\]]+\]:\s*\S+")


def parse_markdown(text: str, opts: ParseOptions | None = None) -> list[Section]:
    opts = opts or ParseOptions()
    b = _Builder()
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    i, n = 0, len(lines)

    # YAML front matter
    if n and lines[0].strip() == "---":
        for j in range(1, min(n, 200)):
            if lines[j].strip() in ("---", "..."):
                i = j + 1
                break

    para: list[str] = []
    para_kind = "para"

    def flush_para():
        nonlocal para, para_kind
        if para:
            b.add(Block(clean_inline(" ".join(para)), para_kind))
        para, para_kind = [], "para"

    in_comment = False
    while i < n:
        line = lines[i]
        stripped = line.strip()

        # multi-line HTML comments (not directives)
        if in_comment:
            if "-->" in line:
                in_comment = False
            i += 1
            continue

        d = match_directive(line)
        if d is not None:
            flush_para()
            b.directive(d)
            i += 1
            continue

        if stripped.startswith("<!--") and "-->" not in stripped:
            flush_para()
            in_comment = True
            i += 1
            continue

        m = _FENCE.match(line)
        if m:
            flush_para()
            fence = m.group(1)[0] * 3
            i += 1
            code: list[str] = []
            while i < n and not lines[i].strip().startswith(fence):
                code.append(lines[i])
                i += 1
            i += 1
            if opts.read_code and code:
                b.add(Block(clean_plain(" ".join(code)), "para"))
            continue

        if not stripped:
            flush_para()
            i += 1
            continue

        m = _ATX.match(line)
        if m:
            flush_para()
            title = clean_inline(m.group(2))
            if title:
                b.heading(title, len(m.group(1)))
            i += 1
            continue

        # setext heading: paragraph line(s) followed by === or ---
        if para and _SETEXT.match(line) and para_kind == "para":
            title = clean_inline(" ".join(para))
            para = []
            b.heading(title, 1 if stripped.startswith("=") else 2)
            i += 1
            continue

        if _HR.match(line):
            flush_para()
            b.add(Block("", "pause", 1200))
            i += 1
            continue

        if stripped.startswith("|") or (stripped.count("|") >= 2 and i + 1 < n and _TABLE_SEP.match(lines[i + 1])):
            flush_para()
            while i < n and "|" in lines[i] and lines[i].strip():
                row = lines[i]
                if opts.read_tables and not _TABLE_SEP.match(row):
                    cells = [clean_inline(c) for c in row.strip().strip("|").split("|")]
                    cells = [c for c in cells if c]
                    if cells:
                        b.add(Block(_ensure_stop(", ".join(cells)), "item"))
                i += 1
            continue

        if _FOOTDEF.match(line) or _LINKDEF.match(line):
            flush_para()
            i += 1
            continue

        m = _LIST.match(line)
        if m and not (para and para_kind == "para" and line.startswith(" " * 4)):
            flush_para()
            para, para_kind = [m.group(1)], "item"
            i += 1
            # lazy continuation lines (indented, not a new item)
            while i < n and lines[i].strip() and not _LIST.match(lines[i]) and lines[i].startswith((" ", "\t")):
                para.append(lines[i].strip())
                i += 1
            if para:
                b.add(Block(_ensure_stop(clean_inline(" ".join(para))), "item"))
            para, para_kind = [], "para"
            continue

        m = _QUOTE.match(line)
        if m:
            if para_kind != "quote":
                flush_para()
                para_kind = "quote"
            para.append(m.group(1))
            i += 1
            continue

        if para_kind != "para":
            flush_para()
        para.append(stripped)
        i += 1

    flush_para()
    return b.finish()


# ----------------------------------------------------------------------------- plain text

_CHAPTER = re.compile(
    r"^\s*((chapter|kapittel|kapitel|chapitre|capítulo|capitolo|hoofdstuk|part|del|teil|book|bok|prologue?|prolog|epilogue?|epilog)\b[^\n]{0,70}"
    r"|[IVXLC]{1,7}\.?)\s*$", re.I)


def parse_plain(text: str, opts: ParseOptions | None = None) -> list[Section]:
    opts = opts or ParseOptions()
    b = _Builder()
    para: list[str] = []
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")

    def flush():
        nonlocal para
        if para:
            b.add(Block(clean_plain(" ".join(para)), "para"))
        para = []

    prev_blank = True
    for idx, line in enumerate(lines):
        stripped = line.strip()
        d = match_directive(line)
        if d is not None:
            flush()
            b.directive(d)
            prev_blank = True
            continue
        if not stripped:
            flush()
            prev_blank = True
            continue
        if re.fullmatch(r"(\*\s*){3,}|[-=_~#]{3,}", stripped):
            flush()
            b.add(Block("", "pause", 1200))
            prev_blank = True
            continue
        if opts.plain_chapter_detect and prev_blank and len(stripped) <= 80 and _CHAPTER.match(stripped):
            nxt = lines[idx + 1].strip() if idx + 1 < len(lines) else ""
            if not para and (not nxt or len(stripped) < 40):
                flush()
                b.heading(stripped, 1)
                prev_blank = True
                continue
        para.append(stripped)
        prev_blank = False
    flush()
    return b.finish()


def parse_text(text: str, fmt: str, opts: ParseOptions | None = None) -> list[Section]:
    return parse_markdown(text, opts) if fmt == "markdown" else parse_plain(text, opts)
