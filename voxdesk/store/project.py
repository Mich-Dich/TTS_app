"""Projects and the workspace that holds them.

Workspace layout (default ~/Voxdesk)::

    Projects/<slug>/project.toml
    Projects/<slug>/pronunciation.tsv
    Projects/<slug>/chats/<chat-slug>/chat.jsonl
    Projects/<slug>/output/<name>/...
    Projects/<slug>/.voxdesk/cache/          synthesized chunk cache
    Scratch/  (free tasks, same layout, flagged scratch = true)
"""
from __future__ import annotations

import shutil
import sys
from dataclasses import dataclass
from pathlib import Path

import tomli_w

if sys.version_info >= (3, 11):
    import tomllib
else:  # pragma: no cover
    import tomli as tomllib

from ..paths import slugify, unique_path
from .chatlog import ChatLog, now_iso

DEFAULT_GEN = {
    "engine": "kokoro",
    "voice": "af_heart",
    "speed": 1.0,
    "tone": "neutral",
    "paragraph_pause_ms": 450,
    "heading_pause_ms": 900,
    "output_dir": "drafts",
    "format": "wav",
    "split_level": 0,          # 0 = one file; 1/2/3 = one file per heading of that level
    "read_code": False,
    "read_tables": False,
    "subtitles": False,
    "max_chars": 320,
    "plain_chapter_detect": True,
}


@dataclass
class ChatRef:
    project: "Project"
    dir: Path
    title: str
    mtime: float

    def open(self) -> ChatLog:
        return ChatLog(self.dir).load()


class Project:
    CONFIG = "project.toml"

    def __init__(self, root: Path):
        self.root = Path(root)
        self.config: dict = {}
        self.reload()

    # ------------------------------------------------------------------ config
    def reload(self) -> None:
        try:
            self.config = tomllib.loads((self.root / self.CONFIG).read_text("utf-8"))
        except (OSError, ValueError):
            self.config = {}
        self.config.setdefault("name", self.root.name)
        self.config.setdefault("outputs", ["drafts", "final"])
        gen = dict(DEFAULT_GEN)
        gen.update(self.config.get("defaults", {}))
        self.config["defaults"] = gen

    def save(self) -> None:
        tmp = self.root / (self.CONFIG + ".tmp")
        tmp.write_text(tomli_w.dumps(self.config), "utf-8")
        tmp.replace(self.root / self.CONFIG)

    @classmethod
    def create(cls, root: Path, name: str, scratch: bool = False) -> "Project":
        root = Path(root)
        (root / "chats").mkdir(parents=True, exist_ok=True)
        cfg = {"name": name, "created": now_iso(), "scratch": scratch,
               "outputs": ["free"] if scratch else ["drafts", "final"],
               "defaults": dict(DEFAULT_GEN, output_dir="free" if scratch else "drafts")}
        (root / cls.CONFIG).write_text(tomli_w.dumps(cfg), "utf-8")
        pron = root / "pronunciation.tsv"
        if not pron.exists():
            pron.write_text("# word<TAB>how to say it   (one per line, case-sensitive)\n"
                            "# Voxdesk\tvox desk\n", "utf-8")
        for o in cfg["outputs"]:
            (root / "output" / o).mkdir(parents=True, exist_ok=True)
        return cls(root)

    @property
    def name(self) -> str:
        return self.config["name"]

    @property
    def is_scratch(self) -> bool:
        return bool(self.config.get("scratch"))

    @property
    def defaults(self) -> dict:
        return self.config["defaults"]

    def set_defaults(self, gen: dict) -> None:
        self.config["defaults"] = {k: gen[k] for k in DEFAULT_GEN if k in gen}
        self.save()

    def rename(self, name: str) -> None:
        self.config["name"] = name
        self.save()

    # ------------------------------------------------------------------ chats
    @property
    def chats_dir(self) -> Path:
        return self.root / "chats"

    def chats(self) -> list[ChatRef]:
        refs = []
        if self.chats_dir.is_dir():
            for d in self.chats_dir.iterdir():
                if (d / ChatLog.FILE).is_file():
                    meta = ChatLog.read_meta(d)
                    refs.append(ChatRef(self, d, meta.get("title", d.name), ChatLog(d).mtime()))
        refs.sort(key=lambda r: r.mtime, reverse=True)
        return refs

    def create_chat(self, title: str) -> ChatLog:
        d = unique_path(self.chats_dir / slugify(title))
        return ChatLog.create(d, title)

    def delete_chat(self, chat_dir: Path) -> Path:
        """Soft delete: move into .trash inside the project."""
        trash = self.root / ".trash"
        trash.mkdir(exist_ok=True)
        dest = unique_path(trash / Path(chat_dir).name)
        shutil.move(str(chat_dir), dest)
        return dest

    def move_chat_to(self, chat_dir: Path, other: "Project") -> Path:
        dest = unique_path(other.chats_dir / Path(chat_dir).name)
        other.chats_dir.mkdir(parents=True, exist_ok=True)
        shutil.move(str(chat_dir), dest)
        return dest

    # ------------------------------------------------------------------ outputs
    def output_names(self) -> list[str]:
        return list(self.config.get("outputs", []))

    def output_path(self, name: str) -> Path:
        p = Path(name)
        p = p if p.is_absolute() else self.root / "output" / name
        p.mkdir(parents=True, exist_ok=True)
        return p

    def add_output(self, name: str) -> None:
        outs = self.config.setdefault("outputs", [])
        if name not in outs:
            outs.append(name)
            self.save()
        self.output_path(name)

    @property
    def cache_dir(self) -> Path:
        p = self.root / ".voxdesk" / "cache"
        p.mkdir(parents=True, exist_ok=True)
        return p

    # ------------------------------------------------------------------ pronunciation
    def pronunciation(self) -> list[tuple[str, str]]:
        pairs = []
        try:
            for line in (self.root / "pronunciation.tsv").read_text("utf-8").splitlines():
                if not line.strip() or line.lstrip().startswith("#") or "\t" not in line:
                    continue
                a, b = line.split("\t", 1)
                if a.strip():
                    pairs.append((a.strip(), b.strip()))
        except OSError:
            pass
        return pairs


class Workspace:
    def __init__(self, root: Path):
        self.root = Path(root).expanduser()
        self.projects_dir = self.root / "Projects"
        self.projects_dir.mkdir(parents=True, exist_ok=True)
        scratch_root = self.root / "Scratch"
        if not (scratch_root / Project.CONFIG).exists():
            Project.create(scratch_root, "Free tasks", scratch=True)
        self.scratch = Project(scratch_root)

    def projects(self) -> list[Project]:
        out = [Project(d) for d in self.projects_dir.iterdir()
               if (d / Project.CONFIG).is_file()]
        out.sort(key=lambda p: p.name.lower())
        return out

    def create_project(self, name: str) -> Project:
        return Project.create(unique_path(self.projects_dir / slugify(name)), name)
