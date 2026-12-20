"""定时备份、数据灾备、状态快照回滚。"""
from __future__ import annotations

import json
import time
import zipfile
from pathlib import Path

from .config import config
from .observability.logger_core import log
from .utils import file_io

ROOT = file_io.ROOT
DATA = ROOT / "data"
BACKUP_DIR = DATA / "backups"


def _stamp() -> str:
    return time.strftime("%Y%m%d_%H%M%S")


def create(note: str = "") -> dict:
    file_io.ensure_dir(BACKUP_DIR)
    name = f"backup_{_stamp()}.zip"
    path = BACKUP_DIR / name
    meta = {"created_at": time.time(), "note": note, "files": 0}
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        for base, dirs, files in _walk(DATA):
            dirs[:] = [d for d in dirs if d not in ("cache", "backups")]
            for f in files:
                p = Path(base) / f
                try:
                    rel = p.relative_to(ROOT)
                except ValueError:
                    continue
                zf.write(p, rel.as_posix())
                meta["files"] += 1
    meta["name"] = name
    meta["size"] = path.stat().st_size
    file_io.write_json(BACKUP_DIR / f"{name}.json", meta)
    _prune()
    log.info("备份完成", {"name": name, "files": meta["files"], "size": meta["size"]})
    return meta


def _walk(path: Path):
    for base, dirs, files in __import__("os").walk(path):
        yield base, dirs, files


def list_backups() -> list[dict]:
    file_io.ensure_dir(BACKUP_DIR)
    out = []
    for p in sorted(BACKUP_DIR.glob("backup_*.zip"), reverse=True):
        meta = file_io.read_json(BACKUP_DIR / f"{p.name}.json", {})
        out.append({"name": p.name, "size": p.stat().st_size,
                    "at": meta.get("created_at", p.stat().st_mtime), "note": meta.get("note", "")})
    return out


def restore(name: str) -> dict:
    path = BACKUP_DIR / name
    if not path.exists():
        return {"ok": False, "error": "备份不存在"}
    try:
        with zipfile.ZipFile(path) as zf:
            zf.extractall(ROOT)
        log.warning("从备份恢复", {"name": name})
        return {"ok": True, "name": name}
    except Exception as exc:
        return {"ok": False, "error": str(exc)[:200]}


def _prune() -> None:
    keep = int(config.get("backup.keep", 12))
    items = sorted(BACKUP_DIR.glob("backup_*.zip"))
    for p in items[:-keep]:
        for target in (p, BACKUP_DIR / f"{p.name}.json"):
            try:
                target.unlink()
            except OSError:
                pass


_last_backup = 0.0


def maybe_auto_backup() -> None:
    global _last_backup
    if not config.get("backup.enabled", True):
        return
    interval = float(config.get("backup.interval_hours", 6)) * 3600
    if time.time() - _last_backup >= interval:
        _last_backup = time.time()
        try:
            create("自动备份")
        except Exception as exc:
            log.error("自动备份失败", {"err": repr(exc)[:160]})
