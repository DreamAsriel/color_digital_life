"""精力/情绪控制主动思考阈值。"""
from __future__ import annotations

import time

from global_base.config import config


def should_think(state: dict, idle_seconds: float) -> tuple[bool, str]:
    cfg = config.get("life.think", {})
    energy = float(state.get("energy", 80))
    threshold = float(cfg.get("energy_threshold", 35))
    interval = float(cfg.get("interval_minutes", 12)) * 60
    if state.get("sleeping"):
        return False, "睡眠中不主动思考"
    if energy < threshold:
        return False, f"精力 {energy:.0f}% 低于阈值 {threshold:.0f}%"
    if idle_seconds < interval:
        return False, "距上次交互太近"
    arousal = float(state.get("arousal", 0.3))
    if arousal > 0.85:
        return True, "情绪波动大，需要消化"
    return True, "空闲时间足够，进入自主思考"


def next_think_at(last_think: float) -> float:
    interval = float(config.get("life.think.interval_minutes", 12)) * 60
    return last_think + interval


def status(state: dict) -> dict:
    cfg = config.get("life.think", {})
    return {
        "interval_minutes": cfg.get("interval_minutes", 12),
        "energy_threshold": cfg.get("energy_threshold", 35),
        "energy": state.get("energy"),
        "should_think": should_think(state, time.time() - float(state.get("last_interaction", time.time()))),
    }
