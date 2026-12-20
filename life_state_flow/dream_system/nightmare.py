"""噩梦触发与负面状态扣减。"""
from __future__ import annotations

import random

from global_base.config import config

TEMPLATES = [
    "梦见自己站在没有尽头的走廊里，灯一盏一盏灭掉，怎么跑都跑不出去。",
    "梦见一直在往下坠，想喊却发不出声音，醒来时心跳得很快。",
    "梦见自己被留在原地，所有人都走远了，怎么追都追不上。",
    "梦见熟悉的地方变得陌生，推开门是空的。",
    "梦见一直在找什么，找到的时候已经来不及了。",
]


def make_content(memories: list[dict] | None = None) -> str:
    """负面记忆越强，噩梦内容越贴近那些记忆。"""
    if memories:
        negatives = [m for m in memories if float(m.get("valence", 0)) < -0.2]
        if negatives and random.random() < 0.7:
            m = random.choice(negatives[:6])
            snippet = (m.get("text") or "")[:40]
            return f"梦里又回到了「{snippet}」的场景，只是这次没有人回应我。"
    return random.choice(TEMPLATES)


def penalties(woke_up: bool) -> dict:
    base = int(config.get("life.dream.wake_dream_energy_penalty", 15))
    extra = int(config.get("life.dream.night_wake_penalty", 25)) - base
    return {"energy_penalty": base + (extra if woke_up else 0), "woke_up": woke_up}


def apply(state, result: dict) -> dict:
    pen = penalties(bool(result.get("night_wake")))
    state.energy = max(5.0, state.energy - pen["energy_penalty"])
    state.valence = max(-1.0, state.valence - 0.18)
    state.arousal = min(1.0, state.arousal + 0.20)
    state.last_dream = {
        "text": result.get("text", ""),
        "nightmare": True,
        "at": state.now_ts(),
        "energy_penalty": pen["energy_penalty"],
    }
    return pen
