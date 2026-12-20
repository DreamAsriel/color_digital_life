"""情绪状态机：命名情绪、基线维护、自然平复。"""
from __future__ import annotations

import math
import time

EMOTIONS = {
    "平静": {"valence": 0.15, "arousal": 0.30, "color": "#8fb8ff"},
    "开心": {"valence": 0.75, "arousal": 0.62, "color": "#ffd479"},
    "兴奋": {"valence": 0.85, "arousal": 0.90, "color": "#ff9f6e"},
    "温柔": {"valence": 0.60, "arousal": 0.28, "color": "#ffb3c8"},
    "疲惫": {"valence": -0.10, "arousal": 0.12, "color": "#9aa7bd"},
    "低落": {"valence": -0.60, "arousal": 0.18, "color": "#6d7fa8"},
    "烦躁": {"valence": -0.45, "arousal": 0.75, "color": "#ff7a6b"},
    "委屈": {"valence": -0.55, "arousal": 0.40, "color": "#b79bff"},
    "害羞": {"valence": 0.45, "arousal": 0.55, "color": "#ff9ec7"},
    "困倦": {"valence": -0.05, "arousal": 0.08, "color": "#7f8aa6"},
    # 《精力、情绪开发方案》的组合命名补充（保留原有十种名称）
    "满足": {"valence": 0.55, "arousal": 0.20, "color": "#f6d38a"},
    "安心": {"valence": 0.40, "arousal": 0.18, "color": "#a8dcc4"},
    "感动": {"valence": 0.70, "arousal": 0.62, "color": "#ffb2a8"},
    "焦虑": {"valence": -0.35, "arousal": 0.68, "color": "#d99adf"},
    "生气": {"valence": -0.50, "arousal": 0.78, "color": "#ff6b5e"},
    "紧张": {"valence": -0.05, "arousal": 0.66, "color": "#c6a4ff"},
}

BASELINE = {"valence": 0.18, "arousal": 0.32, "emotion": "平静"}


def _dist(v: float, a: float, target: dict) -> float:
    return math.hypot(v - target["valence"], a - target["arousal"])


def blend(valence: float, arousal: float, bias: str | None = None) -> str:
    if bias and bias in EMOTIONS:
        return bias
    best, best_d = "平静", 9e9
    for name, target in EMOTIONS.items():
        d = _dist(valence, arousal, target)
        if d < best_d:
            best, best_d = name, d
    return best


def decay(valence: float, arousal: float, dt_hours: float, half_life: float = 5.0,
          target_v: float = BASELINE["valence"], target_a: float = BASELINE["arousal"]) -> tuple[float, float]:
    """情绪向目标（默认基线；可传当前心情）自然平复：指数衰减。"""
    k = 1 - math.pow(0.5, dt_hours / max(0.02, half_life))
    v = valence + (target_v - valence) * k
    a = arousal + (target_a - arousal) * k
    return max(-1.0, min(1.0, v)), max(0.0, min(1.0, a))


def describe(valence: float, arousal: float, control: float = 0.55,
             relationship: float = 0.5, bias: str | None = None) -> dict:
    """按愉悦/唤醒/控制感/关系温度组合命名，并给出混合情绪提示。"""
    v = max(-1.0, min(1.0, float(valence)))
    a = max(0.0, min(1.0, float(arousal)))
    ctrl = max(0.0, min(1.0, float(control)))
    rel = max(0.0, min(1.0, float(relationship)))
    mixed: list[str] = []
    if bias and bias in EMOTIONS:
        name = bias
    elif v >= 0.15:
        if a >= 0.58:
            if rel >= 0.62 and v >= 0.42:
                name = "感动"
            elif v >= 0.72 and a >= 0.78:
                name = "兴奋"
            else:
                name = "开心"
        elif v >= 0.42:
            name = "满足" if rel < 0.62 else "温柔"
        else:
            name = "温柔" if rel >= 0.62 and a < 0.4 else "安心"
    elif v <= -0.12:
        if a >= 0.42:
            if ctrl < 0.42:
                name = "委屈"
            elif v <= -0.42 and ctrl >= 0.55 and a >= 0.55:
                name = "生气"
            elif ctrl < 0.52:
                name = "焦虑"
            else:
                name = "烦躁"
        else:
            name = "低落"
    elif a >= 0.5:
        if ctrl < 0.5 and v < 0.05:
            name = "紧张"
        elif ctrl < 0.55:
            name = "害羞"
        else:
            name = "平静"
    else:
        name = "平静"
    # 允许混合情绪：例如“又开心又委屈/又气又无奈”。
    if v >= 0.28 and ctrl < 0.45 and a >= 0.45:
        mixed.append("委屈")
        if name == "委屈":
            name = "开心"
    if v <= -0.2 and rel >= 0.55 and ctrl < 0.45:
        mixed.append("心软")
    if v <= -0.35 and a >= 0.6 and ctrl >= 0.55:
        mixed.append("生气")
        if name == "生气":
            mixed.remove("生气")
    base = current(v, a)
    base.update({
        "name": name,
        "valence": round(v, 3),
        "arousal": round(a, 3),
        "control": round(ctrl, 3),
        "relationship": round(rel, 3),
        "color": EMOTIONS.get(name, EMOTIONS["平静"])["color"],
        "mixed": mixed[:2],
    })
    return base


def current(valence: float, arousal: float) -> dict:
    name = blend(valence, arousal)
    return {
        "name": name,
        "valence": round(valence, 3),
        "arousal": round(arousal, 3),
        "color": EMOTIONS.get(name, EMOTIONS["平静"])["color"],
        "intensity": round(min(1.0, max(0.0, (abs(valence - BASELINE["valence"]) + abs(arousal - BASELINE["arousal"])) / 1.2)), 3),
    }


def shift(valence: float, arousal: float, dv: float, da: float, weight: float = 1.0) -> tuple[float, float]:
    v = max(-1.0, min(1.0, valence + dv * weight))
    a = max(0.0, min(1.0, arousal + da * weight))
    return v, a
