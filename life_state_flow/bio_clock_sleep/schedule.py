"""生物钟调度：全天活跃度分配、睡眠窗口。"""
from __future__ import annotations

import datetime as dt
import hashlib
import random

from global_base.config import config
from global_base.database.base_db import db
from global_base.utils import time_utils

LEVELS = ("low", "mid", "high")
DEFAULT_MAP = {h: time_utils.activity_level(h) for h in range(24)}


def activity_map() -> dict:
    saved = db.get_kv("activity_map")
    if isinstance(saved, dict) and len(saved) == 24:
        return {int(k): v for k, v in saved.items()}
    return dict(DEFAULT_MAP)


def set_activity_map(mapping: dict) -> dict:
    clean = {}
    for h in range(24):
        v = mapping.get(str(h), mapping.get(h, "mid"))
        clean[str(h)] = v if v in LEVELS else "mid"
    db.set_kv("activity_map", clean)
    return {int(k): v for k, v in clean.items()}


def activity_for(hour: int) -> str:
    return activity_map().get(hour % 24, "mid")


def factor(level: str) -> float:
    return {"low": 0.7, "mid": 1.0, "high": 1.35}.get(level, 1.0)


def sleep_window() -> tuple[tuple[int, int], tuple[int, int]]:
    return (time_utils.parse_hm(config.get("life.sleep.sleep_time", "23:30")),
            time_utils.parse_hm(config.get("life.sleep.wake_time", "07:00")))


def is_night(hour: int | None = None) -> bool:
    hour = time_utils.now().hour if hour is None else hour
    start = time_utils.parse_hm(config.get("life.sleep.night_start", "20:00"))
    end = time_utils.parse_hm(config.get("life.sleep.night_end", "05:00"))
    return time_utils.in_window(hour, start[0], end[0])


def wake_time_for(day: dt.date) -> dt.datetime:
    hm = time_utils.parse_hm(config.get("life.sleep.wake_time", "07:00"))
    jitter = int(config.get("life.sleep.jitter_minutes", 45))
    seed = int(hashlib.md5(f"{day.isoformat()}".encode()).hexdigest()[:8], 16)
    offset = random.Random(seed).randint(-jitter, jitter)
    return time_utils.at_hm(day, hm) + dt.timedelta(minutes=offset)


def sleep_time_for(day: dt.date) -> dt.datetime:
    hm = time_utils.parse_hm(config.get("life.sleep.sleep_time", "23:30"))
    return time_utils.at_hm(day, hm)


def summary() -> dict:
    return {
        "activity": activity_map(),
        "levels": list(LEVELS),
        "sleep_time": config.get("life.sleep.sleep_time"),
        "wake_time": config.get("life.sleep.wake_time"),
        "jitter_minutes": config.get("life.sleep.jitter_minutes"),
        "wake_today": wake_time_for(time_utils.now().date()).strftime("%H:%M"),
        "night": is_night(),
    }
