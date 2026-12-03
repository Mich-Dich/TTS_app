"""Render chat texts as Markdown (headings, bold, lists, code) for the timeline and viewer."""
from __future__ import annotations

import html
import re

from PySide6.QtGui import QTextDocument

from ..text.tone import match_directive
from .theme import T

_FENCE = re.compile(r"^\s{0,3}(```+|~~~+)", re.M)
_DIRECTIVE_LINE = re.compile(r"^\s*(<!--\s*tts\s*:.*?-->|\[\[\s*tts\s*:.*?\]\])\s*$", re.I | re.M)


def _features():
    F = QTextDocument.MarkdownFeature
    # GitHub dialect, but raw HTML is shown as text: "std::option<test>" must not vanish as a tag
    return F.MarkdownDialectGitHub | F.MarkdownNoHTML


def _show_directives(text: str) -> str:
    """`<!-- tts: tone=calm -->` is invisible in normal Markdown; show it as a small code tag."""
    def rep(m):
        d = match_directive(m.group(0))
        inner = re.sub(r"^\s*(<!--|\[\[)\s*|\s*(-->|\]\])\s*$", "", m.group(0))
        return f"`{inner}`" if d is not None else m.group(0)
    return _DIRECTIVE_LINE.sub(rep, text)


def snippet(text: str, limit: int) -> tuple[str, bool]:
    """Cut a Markdown text for a preview without leaving a code fence open."""
    if len(text) <= limit:
        return text, False
    cut = text[:limit]
    para = cut.rfind("\n\n")
    if para > limit * 0.5:
        cut = cut[:para]
    if len(_FENCE.findall(cut)) % 2:
        cut += "\n```"
    return cut.rstrip(), True


_MD_HINTS = re.compile(r"^\s{0,3}#{1,6}\s+\S|\*\*[^*\n]+\*\*|`[^`\n]+`|^\s*[-*+]\s+\S|^\s*\d+[.)]\s+\S"
                       r"|\[[^\]\n]+\]\([^)\s]+\)|^\s{0,3}```", re.M)


def looks_like_markdown(text: str) -> bool:
    return bool(_MD_HINTS.search(text[:20000]))


def _style(body: str, compact: bool) -> str:
    mono = "'IBM Plex Mono','DejaVu Sans Mono',monospace"
    body = body.replace("font-family:'monospace';",
                        f"font-family:{mono}; background-color:{T['panel2']}; color:{T['text']};")
    body = re.sub(r"<pre style=\"", f"<pre style=\"background-color:{T['panel2']}; ", body)
    if compact:   # headings inside a timeline card: smaller
        body = body.replace("font-size:xx-large;", "font-size:large;").replace("font-size:x-large;", "font-size:large;")
    return f"<style>a {{ color:{T['accent']}; }}</style>{body}"


def to_html(text: str, fmt: str = "markdown", compact: bool = False) -> str:
    """HTML for a QLabel / QTextBrowser.

    Markdown items are rendered; "plain" items are rendered too when they contain Markdown
    syntax (a chat answer pasted with `code` and lists), otherwise line breaks are kept.
    """
    if fmt != "markdown" and not looks_like_markdown(text):
        return f"<div style='white-space:pre-wrap'>{html.escape(text)}</div>"
    doc = QTextDocument()
    doc.setMarkdown(_show_directives(text), _features())
    out = doc.toHtml()
    m = re.search(r"<body[^>]*>(.*)</body>", out, re.S)
    return _style(m.group(1) if m else out, compact)


def set_markdown(doc: QTextDocument, text: str) -> None:
    doc.setMarkdown(_show_directives(text), _features())
