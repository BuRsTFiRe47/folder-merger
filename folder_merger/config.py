"""Everything is stored NEXT TO the program: config.json, state.json,
hashes.json, log.txt. Nothing goes to AppData.
Her şey programın YANINDA durur; AppData'ya hiçbir şey yazılmaz."""
from __future__ import annotations

import datetime as dt
import json
import os
import sys
from pathlib import Path

DEFAULTS = {"folder": "", "history": [], "lang": "tr", "theme": "dark"}
LOG_LIMIT = 2_000_000


def app_dir() -> Path:
    if os.environ.get("FOLDER_MERGER_HOME"):
        return Path(os.environ["FOLDER_MERGER_HOME"])
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def writable() -> bool:
    probe = app_dir() / ".write_test"
    try:
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        return True
    except OSError:
        return False


def read_json(name: str) -> dict:
    try:
        data = json.loads((app_dir() / name).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def write_json(name: str, data: dict) -> None:
    """Atomic: a crash while saving never leaves a half file."""
    try:
        target = app_dir() / name
        tmp = target.with_name(name + ".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, target)
    except (OSError, UnicodeError):
        pass


def load() -> dict:
    cfg = {k: (list(v) if isinstance(v, list) else v) for k, v in DEFAULTS.items()}
    cfg.update({k: v for k, v in read_json("config.json").items()
                if k in cfg and isinstance(v, type(cfg[k]))})
    return cfg


def save(cfg: dict) -> None:
    write_json("config.json", cfg)


def append_log(text: str) -> str:
    line = f"[{dt.datetime.now():%Y-%m-%d %H:%M:%S}] {text}"
    try:
        path = app_dir() / "log.txt"
        if path.exists() and path.stat().st_size > LOG_LIMIT:
            os.replace(path, path.with_name("log.old.txt"))
        with open(path, "a", encoding="utf-8", errors="replace") as fh:
            fh.write(line + "\n")
    except OSError:
        pass
    return line


def log_tail(lines: int = 500) -> str:
    try:
        text = (app_dir() / "log.txt").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    return "\n".join(text.splitlines()[-lines:])
