"""Turn a stored text + settings into a worker job payload (shared by GUI and CLI)."""
from __future__ import annotations

from pathlib import Path

from .paths import slugify
from .store.chatlog import ChatLog
from .store.project import Project
from .text.chunker import build_chunks
from .text.parse import ParseOptions, Section, parse_text


def parse_options(gen: dict) -> ParseOptions:
    return ParseOptions(read_code=bool(gen.get("read_code")), read_tables=bool(gen.get("read_tables")),
                        plain_chapter_detect=bool(gen.get("plain_chapter_detect", True)))


def sections_for(text: str, fmt: str, gen: dict) -> list[Section]:
    return parse_text(text, fmt, parse_options(gen))


def build_payload(project: Project, log: ChatLog, text_item: dict, job_item: dict,
                  app_settings: dict) -> dict:
    gen = job_item["settings"]
    text = log.read_text(text_item)
    sections = sections_for(text, text_item.get("format", "plain"), gen)
    chunks = build_chunks(sections, gen, job_item.get("overrides") or {}, project.pronunciation())
    src = text_item.get("source")
    base = slugify(Path(src).stem) if src else slugify(log.title)
    return {
        "job_id": job_item["id"],
        "chat_dir": str(log.dir),
        "text_id": text_item["id"],
        "engine": gen["engine"],
        "chunks": [c.to_dict() for c in chunks],
        "sections": [{"index": s.index, "title": s.title, "level": s.level, "cont": s.cont} for s in sections],
        "cache_dir": str(project.cache_dir),
        "out_dir": str(project.output_path(gen.get("output_dir") or project.output_names()[0])),
        "project_root": str(project.root),
        "base": base,
        "format": gen.get("format", "wav"),
        "split_level": int(gen.get("split_level", 0)),
        "subtitles": bool(gen.get("subtitles")),
        "app_settings": app_settings,
    }
