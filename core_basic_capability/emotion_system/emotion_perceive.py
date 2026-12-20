"""从对话 / 事件 / 环境中感知情绪触发。"""
from __future__ import annotations

import re

POSITIVE = ["开心", "喜欢", "爱你", "想你", "谢谢", "厉害", "棒", "好耶", "可爱", "温柔", "抱抱", "摸摸", "乖", "加油",
            "晚安", "早安", "辛苦", "漂亮", "好听", "厉害啊", "哈哈", "嘿嘿", "太好了", "幸福", "陪", "想见", "想你啦"]
NEGATIVE = ["烦", "滚", "讨厌", "笨", "蠢", "闭嘴", "别烦", "伤心", "难过", "哭", "累", "压力", "失败", "垃圾", "恶心",
            "恨", "孤单", "焦虑", "崩溃", "失眠", "痛", "分手", "吵架", "生气", "无语", "失望"]
INTENSE = ["！", "!", "！！", "!!!", "啊啊", "呜呜", "艹", " fucking"]

SIGNALS = {
    "praise": ["厉害", "好看", "好听", "温柔", "可爱", "喜欢"],
    "affection": ["爱你", "想你", "抱抱", "贴贴", "亲亲", "想你啦"],
    "lonely": ["孤单", "一个人", "没人", "陪我"],
    "stress": ["压力", "累", "加班", "考试", "失眠", "焦虑"],
    "apology": ["对不起", "抱歉", "原谅", "我错了"],
}


def _count(text: str, words: list[str]) -> int:
    return sum(text.count(w) for w in words)


def perceive(text: str, energy: float = 80, relation: float = 0.5) -> dict:
    """返回情绪触发量：dv/da 以及信号标签。"""
    text = (text or "").strip()
    t = text.lower()
    pos, neg = _count(text, POSITIVE), _count(text, NEGATIVE)
    exclaim = _count(text, INTENSE)
    signals = [k for k, words in SIGNALS.items() if _count(text, words) > 0]

    dv = 0.0
    da = 0.0
    dv += min(2.2, pos) * 0.10
    dv -= min(2.2, neg) * 0.12
    da += min(2.5, exclaim) * 0.06
    if "affection" in signals:
        dv += 0.12
        da += 0.05
    if "lonely" in signals:
        dv -= 0.08
    if "stress" in signals:
        dv -= 0.06
        da += 0.06
    if "apology" in signals:
        dv += 0.05
    if "?" in text or "？" in text:
        da += 0.02
    if re.search(r"[😭😢💔]|呜呜|QAQ", text):
        dv -= 0.10
    if re.search(r"[😊😄🥰❤️💕]|哈哈", text):
        dv += 0.08
    if energy < 35:
        da -= 0.05
    # 关系越亲近，正负反馈影响越大
    scale = 0.7 + relation * 0.6
    return {
        "dv": round(dv * scale, 3),
        "da": round(da * scale, 3),
        "signals": signals,
        "positive_score": pos,
        "negative_score": neg,
    }


def perceive_event(kind: str, payload: dict | None = None) -> dict:
    """事件/环境触发情绪偏移。"""
    table = {
        "message": (0.03, 0.02),
        "nightmare": (-0.30, 0.25),
        "good_dream": (0.20, 0.05),
        "hungry": (-0.08, 0.05),
        "feed": (0.10, 0.02),
        "rain": (-0.05, -0.02),
        "sunny": (0.08, 0.03),
        "memory_recall": (0.04, 0.01),
        "praise": (0.12, 0.04),
        "ignored": (-0.06, -0.01),
        "platform_msg": (0.03, 0.02),
        "env_event": (0.02, 0.01),
    }
    dv, da = table.get(kind, (0.0, 0.0))
    return {"dv": dv, "da": da, "signals": [kind], "payload": payload or {}}
