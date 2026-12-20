"""记忆分类、优先级、隔离等级与自动衰减。"""
from __future__ import annotations

import time

from global_base.config import config

CATEGORIES = {
    "chat": "日常对话", "event": "事件经历", "emotion": "情感瞬间", "preference": "偏好",
    "knowledge": "知识", "identity": "身份信息", "relationship": "关系", "dream": "梦境",
}
PRIORITIES = {"core": 1.0, "important": 0.7, "normal": 0.45, "fragment": 0.22}
ISOLATION = {"public": 0, "shared": 1, "private": 2, "secret": 3}

KEYWORDS = {
    "identity": ["我叫", "我的名字", "生日", "住在", "我是", "年龄", "工作"],
    "preference": ["喜欢", "讨厌", "最爱", "不喜欢", "习惯", "偏好"],
    "emotion": ["难过", "开心", "生气", "委屈", "想你", "害怕", "感动"],
    "dream": ["梦到", "梦见", "噩梦"],
    "knowledge": ["知道", "原理", "定义", "叫做", "意思是"],
}


def classify(text: str, hint: str = "") -> tuple[str, str]:
    if hint in CATEGORIES:
        return hint, "normal"
    for cat, words in KEYWORDS.items():
        if any(w in text for w in words):
            return cat, "important" if cat in ("identity", "preference") else "normal"
    return "chat", "fragment"


def decay_weight(item: dict, now: float | None = None) -> float:
    """长期未被唤醒的低价值记忆降低召回优先级。"""
    now = now or time.time()
    half_life_days = float(config.get("memory.decay_half_life_days", 21))
    base = float(item.get("weight", PRIORITIES.get(item.get("priority", "normal"), 0.45)))
    last = float(item.get("last_recalled") or item.get("created_at") or now)
    days = max(0.0, (now - last) / 86400.0)
    decayed = base * (0.5 ** (days / max(1.0, half_life_days)))
    recalls = int(item.get("recall_count", 0))
    boost = 1.0 + min(0.5, recalls * 0.06)
    return round(max(float(config.get("memory.min_weight", 0.05)), decayed * boost), 4)


def priority_label(weight: float) -> str:
    if weight >= 0.8:
        return "core"
    if weight >= 0.55:
        return "important"
    if weight >= 0.3:
        return "normal"
    return "fragment"


def isolation_level(text: str) -> str:
    for word in ("密码", "身份证", "银行卡", "住址", "手机号"):
        if word in text:
            return "secret"
    return str(config.get("memory.isolation_default", "private"))
