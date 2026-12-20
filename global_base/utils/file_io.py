"""全局文件读写、路径管理与原子写入。"""
from __future__ import annotations

import json
import os
import shutil
import tempfile
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
DATA_DIR = ROOT / "data"
_LOCK = threading.RLock()


def ensure_dir(path: str | Path) -> Path:
    p = Path(path)
    p.mkdir(parents=True, exist_ok=True)
    return p


def read_json(path: str | Path, default=None):
    p = Path(path)
    if not p.exists():
        return default
    try:
        with open(p, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def write_json(path: str | Path, data, indent: int = 2) -> Path:
    p = Path(path)
    ensure_dir(p.parent)
    with _LOCK:
        fd, tmp = tempfile.mkstemp(dir=str(p.parent), prefix=".tmp_", suffix=".json")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=indent)
            os.replace(tmp, p)
        finally:
            if os.path.exists(tmp):
                try:
                    os.remove(tmp)
                except OSError:
                    pass
    return p


def read_text(path: str | Path, default: str = "") -> str:
    p = Path(path)
    if not p.exists():
        return default
    try:
        return p.read_text(encoding="utf-8")
    except Exception:
        return default


def write_text(path: str | Path, text: str) -> Path:
    p = Path(path)
    ensure_dir(p.parent)
    with _LOCK:
        p.write_text(text, encoding="utf-8")
    return p


def append_text(path: str | Path, text: str) -> None:
    p = Path(path)
    ensure_dir(p.parent)
    with _LOCK:
        with open(p, "a", encoding="utf-8") as f:
            f.write(text)


def copy_tree(src: str | Path, dst: str | Path) -> None:
    src, dst = Path(src), Path(dst)
    if not src.exists():
        return
    ensure_dir(dst)
    shutil.copytree(src, dst, dirs_exist_ok=True)


def remove_tree(path: str | Path) -> None:
    p = Path(path)
    if p.exists():
        shutil.rmtree(p, ignore_errors=True)


def dir_size(path: str | Path) -> int:
    total = 0
    for base, _dirs, files in os.walk(path):
        for name in files:
            try:
                total += os.path.getsize(os.path.join(base, name))
            except OSError:
                pass
    return total
