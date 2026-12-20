"""状态时序记录，供趋势曲线使用。"""
from __future__ import annotations

import time

from global_base.database.base_db import db

COL = "state_timeline"


def sample(state: dict, force: bool = False) -> None:
    now = time.time()
    col = db.col(COL)
    items = col.all()
    last = items[-1] if items else None
    if last and not force and now - last.get("t", 0) < 55:
        return
    col.insert({
        "t": now,
        "energy": state.get("energy"),
        "hunger": state.get("hunger"),
        "valence": state.get("valence"),
        "arousal": state.get("arousal"),
        "emotion": state.get("emotion"),
        "sleeping": state.get("sleeping"),
    })
    all_items = col.all()
    if len(all_items) > 2000:
        col.replace_all(all_items[-1500:])


def series(minutes: int = 180, limit: int = 400) -> list[dict]:
    cutoff = time.time() - minutes * 60
    items = [i for i in col_all() if i.get("t", 0) >= cutoff]
    return items[-limit:]


def col_all() -> list[dict]:
    return db.col(COL).all()
