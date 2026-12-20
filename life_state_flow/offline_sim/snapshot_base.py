"""停机状态快照保存。"""
from __future__ import annotations

import time

from global_base.database.base_db import db
from global_base.utils import file_io

PATH = file_io.ROOT / "data" / "state_snapshot" / "live_state.json"


def save(state: dict) -> None:
    payload = dict(state)
    payload["saved_at"] = time.time()
    file_io.write_json(PATH, payload)


def load() -> dict | None:
    data = file_io.read_json(PATH)
    return data if isinstance(data, dict) else None


def history(limit: int = 24) -> list[dict]:
    items = db.col("snapshots").all()
    return items[-limit:][::-1]


def archive(state: dict, note: str = "") -> dict:
    return db.col("snapshots").insert({"note": note, "state": state})
