"""日间小睡与精力对数恢复。"""
from __future__ import annotations

import random

from global_base.config import config
from global_base.utils import time_utils


def nap_duration_minutes() -> int:
    lo = int(config.get("life.nap_min_minutes", 15))
    hi = int(config.get("life.nap_max_minutes", 120))
    if hi <= lo:
        return lo
    # 偏短的小睡更常见
    return int(random.triangular(lo, hi, lo + (hi - lo) * 0.35))


def recover(minutes: float) -> float:
    return round(time_utils.nap_recover(minutes), 2)


def should_nap(energy: float, idle_minutes: float) -> bool:
    cfg = config.get("life.sleep", {})
    if energy >= float(cfg.get("day_fatigue_energy", 35)):
        return False
    return idle_minutes >= float(cfg.get("nap_idle_minutes", 10))
