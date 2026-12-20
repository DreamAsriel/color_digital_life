"""昼夜梦境概率与噩梦判定。"""
from __future__ import annotations

import random

from global_base.config import config


def base_probability(kind: str) -> float:
    if kind == "nap":
        return float(config.get("life.dream.nap_probability", 0.20))
    return float(config.get("life.dream.night_probability", 0.55))


def negative_intensity(memories: list[dict]) -> float:
    """从负面记忆强度评估（0~1）。"""
    if not memories:
        return 0.0
    scores = []
    for m in memories:
        valence = float(m.get("valence", 0.0))
        weight = float(m.get("weight", 0.5))
        if valence < 0:
            scores.append(min(1.0, abs(valence) * weight * 1.6))
    if not scores:
        return 0.0
    scores.sort(reverse=True)
    return sum(scores[:5]) / min(5, len(scores))


def nightmare_probability(neg_intensity: float) -> float:
    floor = float(config.get("life.dream.nightmare_floor", 0.02))
    return max(floor, min(0.55, floor + neg_intensity * 0.53))


def roll(kind: str, neg_intensity: float) -> dict:
    """返回本次睡眠的梦境结果。"""
    if kind == "nap":
        # 恢复精力的小睡不做梦
        return {"dream": False, "nightmare": False, "kind": kind}
    if random.random() > base_probability(kind):
        return {"dream": False, "nightmare": False, "kind": kind}
    nightmare_p = nightmare_probability(neg_intensity)
    if random.random() < nightmare_p:
        return {"dream": True, "nightmare": True, "kind": kind, "probability": round(nightmare_p, 3)}
    good_p = float(config.get("life.dream.good_dream_probability", 0.45))
    return {"dream": True, "nightmare": False, "good": random.random() < good_p, "kind": kind}
