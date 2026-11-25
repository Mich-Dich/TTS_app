"""XDG-aware paths and small file helpers."""
from __future__ import annotations

import json
import os
import re
import unicodedata
from pathlib import Path


def _xdg(var: str, default: str) -> Path:
    return Path(os.environ.get(var) or Path.home() / default)


CONFIG_DIR = _xdg("XDG_CONFIG_HOME", ".config") / "voxdesk"
DATA_DIR = _xdg("XDG_DATA_HOME", ".local/share") / "voxdesk"
CACHE_DIR = _xdg("XDG_CACHE_HOME", ".cache") / "voxdesk"
SETTINGS_FILE = CONFIG_DIR / "settings.json"

DEFAULT_SETTINGS = {
    "workspace": str(Path.home() / "Voxdesk"),
    "device": "auto",            # auto | cpu | cuda
    "piper_voice_dir": str(DATA_DIR / "piper-voices"),
    "chatterbox_ref_dir": str(DATA_DIR / "voice-refs"),
    "scratch_keep_days": 0,      # 0 = keep forever
}


def load_settings() -> dict:
    s = dict(DEFAULT_SETTINGS)
    try:
        s.update(json.loads(SETTINGS_FILE.read_text("utf-8")))
    except (OSError, ValueError):
        pass
    return s


def save_settings(s: dict) -> None:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    tmp = SETTINGS_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(s, indent=2), "utf-8")
    tmp.replace(SETTINGS_FILE)


def slugify(text: str, max_len: int = 48) -> str:
    """Filesystem-friendly slug that keeps letters like æøå readable-ish."""
    t = unicodedata.normalize("NFKD", text)
    t = "".join(c for c in t if not unicodedata.combining(c))
    t = t.replace("ø", "o").replace("Ø", "O").replace("æ", "ae").replace("Æ", "AE").replace("ß", "ss")
    t = re.sub(r"[^A-Za-z0-9]+", "-", t).strip("-").lower()
    return (t[:max_len].rstrip("-")) or "untitled"


def unique_path(path: Path) -> Path:
    """Return path, or path with -2, -3 ... suffix if it exists."""
    if not path.exists():
        return path
    stem, suf, i = path.stem, path.suffix, 2
    while True:
        p = path.with_name(f"{stem}-{i}{suf}")
        if not p.exists():
            return p
        i += 1
