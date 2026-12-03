"""Append-only JSON Lines chat log.

Layout of one chat directory::

    chat.jsonl          one JSON object per line, only ever appended
    texts/NNNN-name.md  large inputs (sidecar files), referenced by `text_ref`

Event types
-----------
meta    first line: id, title, created
text    an input text. Inline `text` (small) or `text_ref` (sidecar file).
job     a generation request for a text (settings snapshot + section overrides)
jobstate  progress/state update for a job (running/done/cancelled/error)
audio   generated output: list of files, linked to a text and a job
edit    {"target": id, "set": {...}} shallow update of an earlier item (null removes a key)
delete  {"target": id}
title   rename the chat

Readers fold the log into an ordered dict of items. A torn last line (crash
while writing) is ignored.
"""
from __future__ import annotations

import hashlib
import json
import os
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Iterator

from ..paths import slugify

INLINE_LIMIT = 16 * 1024  # bytes; larger texts go to sidecar files
FORMAT_VERSION = 1


def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:10]}"


class ChatLog:
    FILE = "chat.jsonl"

    def __init__(self, directory: Path):
        self.dir = Path(directory)
        self.path = self.dir / self.FILE
        self.meta: dict = {}
        self.items: dict[str, dict] = {}
        self._loaded = False

    # ------------------------------------------------------------------ create/load
    @classmethod
    def create(cls, directory: Path, title: str) -> "ChatLog":
        directory = Path(directory)
        directory.mkdir(parents=True, exist_ok=False)
        log = cls(directory)
        log._append({"v": FORMAT_VERSION, "type": "meta", "id": new_id("c"),
                     "title": title, "created": now_iso()})
        log._loaded = True
        return log

    def iter_events(self) -> Iterator[dict]:
        try:
            fh = open(self.path, "r", encoding="utf-8")
        except FileNotFoundError:
            return
        with fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    yield json.loads(line)
                except ValueError:
                    continue  # torn/corrupt line: skip, never crash

    def load(self) -> "ChatLog":
        self.meta, self.items = {}, {}
        for ev in self.iter_events():
            self._apply(ev)
        self._loaded = True
        return self

    def ensure_loaded(self) -> "ChatLog":
        if not self._loaded:
            self.load()
        return self

    @staticmethod
    def read_meta(directory: Path) -> dict:
        """Cheap: read only the first line plus any later title events."""
        meta: dict = {}
        p = Path(directory) / ChatLog.FILE
        try:
            with open(p, "r", encoding="utf-8") as fh:
                first = fh.readline()
                meta = json.loads(first) if first.strip() else {}
                # titles can change; scan only short lines for speed
                for line in fh:
                    if len(line) < 2000 and '"type":"title"' in line:
                        try:
                            ev = json.loads(line)
                            if ev.get("type") == "title":
                                meta["title"] = ev.get("title", meta.get("title"))
                        except ValueError:
                            pass
        except (OSError, ValueError):
            pass
        return meta

    # ------------------------------------------------------------------ folding
    def _apply(self, ev: dict) -> None:
        t = ev.get("type")
        if t == "meta":
            self.meta = dict(ev)
        elif t == "title":
            self.meta["title"] = ev.get("title", self.meta.get("title"))
        elif t == "edit":
            item = self.items.get(ev.get("target"))
            if item is not None:
                for k, v in ev.get("set", {}).items():
                    if v is None:
                        item.pop(k, None)     # None = remove the key (e.g. text -> text_ref)
                    else:
                        item[k] = v
        elif t == "delete":
            self.items.pop(ev.get("target"), None)
        elif t == "jobstate":
            job = self.items.get(ev.get("target"))
            if job is not None:
                job["state"] = ev.get("state")
                for k in ("done", "total", "error"):
                    if k in ev:
                        job[k] = ev[k]
        elif "id" in ev:
            self.items[ev["id"]] = dict(ev)

    def _append(self, ev: dict) -> dict:
        ev.setdefault("ts", now_iso())
        line = json.dumps(ev, ensure_ascii=False, separators=(",", ":"))
        self.dir.mkdir(parents=True, exist_ok=True)
        with open(self.path, "a", encoding="utf-8") as fh:
            fh.write(line + "\n")
            fh.flush()
            os.fsync(fh.fileno())
        self._apply(ev)
        return ev

    # ------------------------------------------------------------------ public API
    @property
    def title(self) -> str:
        return self.meta.get("title", self.dir.name)

    def rename(self, title: str) -> None:
        self._append({"type": "title", "title": title})

    def add_text(self, text: str, fmt: str, source: str | None = None) -> dict:
        """Store an input text. Large texts are written to a sidecar file."""
        ev = {"type": "text", "id": new_id("t"), "format": fmt,
              "chars": len(text), "words": len(text.split())}
        if source:
            ev["source"] = source
        ev.update(self._text_fields(text, fmt, source))
        return self._append(ev)

    def _text_fields(self, text: str, fmt: str, source: str | None) -> dict:
        """Inline `text` for small inputs, else a new sidecar file (never overwrites one)."""
        data = text.encode("utf-8")
        if len(data) <= INLINE_LIMIT:
            return {"text": text}
        texts = self.dir / "texts"
        texts.mkdir(parents=True, exist_ok=True)
        n = len(list(texts.iterdir())) + 1
        stem = slugify(Path(source).stem if source else "text", 40)
        ext = ".md" if fmt == "markdown" else ".txt"
        rel = f"texts/{n:04d}-{stem}{ext}"
        while (self.dir / rel).exists():
            n += 1
            rel = f"texts/{n:04d}-{stem}{ext}"
        tmp = self.dir / (rel + ".tmp")
        tmp.write_bytes(data)
        tmp.replace(self.dir / rel)
        return {"text_ref": rel, "bytes": len(data), "sha": hashlib.sha1(data).hexdigest()}

    def update_text(self, item_id: str, text: str, fmt: str | None = None, **extra) -> dict:
        """Replace the content of a text item (edit in the chat history).

        Logged as an `edit` event; a large text gets a new sidecar file so earlier
        versions stay on disk and the log stays append-only.
        """
        item = self.items[item_id]
        fmt = fmt or item.get("format", "plain")
        fields = {"format": fmt, "chars": len(text), "words": len(text.split()),
                  "edited": now_iso(), **self._text_fields(text, fmt, item.get("source")), **extra}
        if "text" in fields:   # switched (or stayed) inline: drop sidecar keys
            fields.update(text_ref=None, bytes=None, sha=None)
        else:
            fields["text"] = None
        self.edit(item_id, **fields)
        return self.items[item_id]

    def read_text(self, item: dict) -> str:
        if "text" in item:
            return item["text"]
        return (self.dir / item["text_ref"]).read_text("utf-8", errors="replace")

    def preview_text(self, item: dict, limit: int = 600) -> str:
        if "text" in item:
            return item["text"][:limit]
        with open(self.dir / item["text_ref"], "r", encoding="utf-8", errors="replace") as fh:
            return fh.read(limit)

    def add_job(self, text_id: str, settings: dict, overrides: dict, n_chunks: int) -> dict:
        return self._append({"type": "job", "id": new_id("j"), "of": text_id,
                             "settings": settings, "overrides": overrides,
                             "total": n_chunks, "done": 0, "state": "queued"})

    def set_job_state(self, job_id: str, state: str, **extra) -> None:
        self._append({"type": "jobstate", "target": job_id, "state": state, **extra})

    def add_audio(self, text_id: str, job_id: str, files: list[dict], settings: dict) -> dict:
        return self._append({"type": "audio", "id": new_id("a"), "of": text_id, "job": job_id,
                             "files": files, "engine": settings.get("engine"),
                             "voice": settings.get("voice"), "speed": settings.get("speed"),
                             "tone": settings.get("tone"), "star": False})

    def edit(self, target: str, **fields) -> None:
        self._append({"type": "edit", "target": target, "set": fields})

    def delete(self, target: str) -> None:
        self._append({"type": "delete", "target": target})

    def compact(self) -> None:
        """Rewrite the log with only the folded state (removes edit/delete history)."""
        self.ensure_loaded()
        tmp = self.path.with_suffix(".jsonl.tmp")
        with open(tmp, "w", encoding="utf-8") as fh:
            fh.write(json.dumps(self.meta, ensure_ascii=False) + "\n")
            for item in self.items.values():
                fh.write(json.dumps(item, ensure_ascii=False, separators=(",", ":")) + "\n")
            fh.flush()
            os.fsync(fh.fileno())
        tmp.replace(self.path)

    def mtime(self) -> float:
        try:
            return self.path.stat().st_mtime
        except OSError:
            return time.time()
