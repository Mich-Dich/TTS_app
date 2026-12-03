"""Make code-ish tokens in prose speakable.

TTS engines treat ':' as a clause break, so ``std::option<test>`` used to be read
as "std <pause> <pause> option" (and the ``<test>`` part was dropped as an HTML
tag in Markdown). This turns such tokens into something a voice reads in one go:

    std::option<test>            -> std option of test
    HashMap<String, Vec<u8>>     -> HashMap of String, Vec of u8
    ::global / Foo::bar()        -> global / Foo bar
    ptr->next                    -> ptr next

Ordinary prose (times like 10:30, "a < b", "Note: ...") is left alone.
"""
from __future__ import annotations

import re

# identifier::identifier (also ~destructors and leading ::)
_SCOPE = re.compile(r"(?<!:)::(?=[~\w])")
# member access without spaces: a->b
_ARROW = re.compile(r"(?<=[\w)\]])->(?=[A-Za-z_])")
# empty call parens right after an identifier: foo() -> foo
_EMPTY_CALL = re.compile(r"(?<=\w)\(\)")
# characters allowed inside generic brackets
_GEN_OK = re.compile(r"[\w:,*&\[\]. '<>]")
_MAX_GENERIC = 120


def _match_generic(s: str, start: int) -> int:
    """s[start] == '<'. Return index of the matching '>' or -1 if this isn't a generic."""
    depth = 0
    i = start
    end = min(len(s), start + _MAX_GENERIC)
    while i < end:
        c = s[i]
        if c == "<":
            depth += 1
        elif c == ">":
            depth -= 1
            if depth == 0:
                return i
        elif not _GEN_OK.match(c):
            return -1
        elif c == " " and s[i - 1] != ",":
            return -1          # spaces only after a comma: "a<b and c>d" is not a generic
        i += 1
    return -1


def _generics(s: str) -> str:
    out: list[str] = []
    i = 0
    n = len(s)
    while i < n:
        c = s[i]
        if c == "<" and i > 0 and (s[i - 1].isalnum() or s[i - 1] == "_"):
            j = _match_generic(s, i)
            inner = s[i + 1:j] if j > 0 else ""
            if j > 0 and inner.strip(" ,"):
                out.append(" of " + _generics(inner).strip())
                i = j + 1
                continue
        out.append(c)
        i += 1
    return "".join(out)


def speakable_code(text: str) -> str:
    if "::" not in text and "<" not in text and "->" not in text and "()" not in text:
        return text
    s = _generics(text) if "<" in text else text
    s = _SCOPE.sub(" ", s)
    s = _ARROW.sub(" ", s)
    s = _EMPTY_CALL.sub("", s)
    return re.sub(r"[ \t]{2,}", " ", s).strip()
