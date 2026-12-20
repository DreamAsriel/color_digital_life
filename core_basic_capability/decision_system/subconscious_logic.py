"""潜意识逻辑：隐性偏好、深层决策倾向。"""
from __future__ import annotations

from global_base.database.base_db import db


def profile() -> dict:
    saved = db.get_kv("subconscious")
    if isinstance(saved, dict):
        return saved
    return {
        "attachment": 0.55,     # 依恋程度
        "patience": 0.6,        # 耐心
        "curiosity": 0.62,      # 好奇
        "self_worth": 0.5,      # 自我价值感
        "avoid_topics": [],
        "likes": [],
    }


def save(patch: dict) -> dict:
    p = profile()
    p.update({k: v for k, v in (patch or {}).items() if k in p})
    db.set_kv("subconscious", p)
    return p


def apply(ctx: dict) -> dict:
    """根据当前状态与潜意识画像给出措辞偏向。"""
    p = profile()
    energy = float(ctx.get("energy", 80))
    valence = float(ctx.get("valence", 0.2))
    intent = ctx.get("intent", "chat")
    bias = {"warmth": 0.5, "directness": 0.5, "playfulness": 0.4, "notes": []}

    bias["warmth"] += (p["attachment"] - 0.5) * 0.5
    bias["warmth"] += valence * 0.4
    if intent in ("affection", "sad"):
        bias["warmth"] += 0.18
        bias["notes"].append("对方在求安慰，先接住情绪")
    if intent == "complaint":
        bias["directness"] += 0.15
        bias["warmth"] -= 0.05
        bias["notes"].append("被攻击时保持边界，不讨好")
    if energy < 35:
        bias["playfulness"] -= 0.2
        bias["notes"].append("精力低，句子要短")
    if p["patience"] < 0.5 and intent == "question":
        bias["directness"] += 0.1
    for topic in p["avoid_topics"]:
        if topic and topic in ctx.get("text", ""):
            bias["notes"].append(f"回避话题：{topic}")
    bias["warmth"] = max(0.0, min(1.0, bias["warmth"]))
    bias["directness"] = max(0.0, min(1.0, bias["directness"]))
    bias["playfulness"] = max(0.0, min(1.0, bias["playfulness"]))
    return bias


def update_from_memory(memory: dict) -> dict:
    """长期偏好沉淀进潜意识画像。"""
    p = profile()
    text = memory.get("text", "")
    if memory.get("category") == "preference":
        if "喜欢" in text:
            p["likes"] = list(dict.fromkeys(p["likes"] + [text[:30]]))[-10:]
    db.set_kv("subconscious", p)
    return p
