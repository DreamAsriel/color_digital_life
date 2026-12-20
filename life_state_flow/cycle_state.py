"""生理周期：按女性生理周期规律计算阶段，并给出精力/情绪影响。"""
from __future__ import annotations

import datetime as dt

from global_base.config import config
from global_base.utils import time_utils


def cfg() -> dict:
    return config.get("cycle", {}) or {}


def _parse_date(text: str):
    try:
        return dt.date.fromisoformat(str(text)[:10])
    except Exception:
        return None


def info(day: dt.date | None = None) -> dict:
    c = cfg()
    today = day or time_utils.now().date()
    length = max(20, min(45, int(c.get("length_days", 28))))
    period = max(2, min(10, int(c.get("period_days", 5))))
    start = _parse_date(c.get("last_start", ""))
    base = {
        "enabled": bool(c.get("enabled")),
        "length_days": length,
        "period_days": period,
        "last_start": start.isoformat() if start else "",
        "phase": "未设置",
        "cycle_day": 0,
        "next_period": "",
        "days_until": None,
        "defined": bool(start),
        "note": c.get("note", ""),
    }
    if not start:
        return base
    if today < start:
        base["phase"] = "未开始"
        base["next_period"] = start.isoformat()
        base["days_until"] = (start - today).days
        return base
    offset = max(7, min(20, int(c.get("ovulation_offset", 14))))
    cycle_day = (today - start).days % length + 1
    ovulation_day = max(period + 1, length - offset + 1)
    if cycle_day <= period:
        phase = "经期"
    elif abs(cycle_day - ovulation_day) <= 2:
        phase = "排卵期"
    elif cycle_day < ovulation_day:
        phase = "卵泡期"
    else:
        phase = "黄体期"
    cycles = (today - start).days // length
    next_start = start + dt.timedelta(days=(cycles + 1) * length)
    base.update({
        "phase": phase, "cycle_day": cycle_day,
        "next_period": next_start.isoformat(),
        "days_until": (next_start - today).days,
    })
    return base


def modifiers() -> dict:
    """阶段对精力/情绪/饱食度的温和影响（每小时）。"""
    i = info()
    if not i.get("enabled") or not i.get("defined"):
        return {"energy_per_hour": 0.0, "valence_bias": 0.0, "note": ""}
    phase = i["phase"]
    table = {
        "经期": {"energy_per_hour": -0.35, "valence_bias": -0.06, "note": "经期：容易累、情绪偏低"},
        "卵泡期": {"energy_per_hour": 0.10, "valence_bias": 0.05, "note": "卵泡期：精力回升"},
        "排卵期": {"energy_per_hour": 0.12, "valence_bias": 0.07, "note": "排卵期：状态较好"},
        "黄体期": {"energy_per_hour": -0.12, "valence_bias": -0.04, "note": "黄体期：容易疲惫、嘴馋"},
    }
    return table.get(phase, {"energy_per_hour": 0.0, "valence_bias": 0.0, "note": ""})


def update(patch: dict) -> dict:
    current = dict(cfg())
    for key in ("enabled", "length_days", "period_days", "last_start", "ovulation_offset", "note"):
        if key in patch and patch[key] is not None:
            current[key] = patch[key]
    config.set("cycle", current)
    return info()
