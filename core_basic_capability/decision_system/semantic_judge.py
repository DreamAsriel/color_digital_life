"""语义解析：用户意图、情绪隐性判断、紧急度。"""
from __future__ import annotations

import re

INTENTS = {
    "greeting": ["你好", "在吗", "早安", "hi", "hello", "嗨", "在不在"],
    "affection": ["爱你", "想你", "喜欢你", "抱抱", "亲亲", "贴贴", "想你啦"],
    "praise": ["厉害", "好看", "好听", "温柔", "可爱", "真棒", "优秀"],
    "complaint": ["烦", "讨厌", "滚", "闭嘴", "别烦", "无语", "生气"],
    "sad": ["难过", "伤心", "哭", "委屈", "崩溃", "孤单", "焦虑", "压力", "累死", "好累",
            "累", "不想动", "没力气", "心累", "难受", "撑不住", "什么都不想干"],
    "question": ["为什么", "怎么", "能不能", "可不可以", "是不是"],
    "request": ["帮我", "给我", "写", "画", "查", "做个", "生成", "翻译"],
    "farewell": ["拜拜", "再见", "去睡", "先这样", "回头聊", "晚安"],
    "feed": ["吃饭", "吃了吗", "饿", "投喂"],
}

HIDDEN = {
    "lonely": ["没事", "随便", "都行", "算了", "不用了"],
    "anxious": ["怎么办", "来不及", "怕", "担心"],
    "tired": ["好累", "不想动", "困", "熬夜"],
    "seeking": ["陪陪我", "在吗", "理我", "看看我"],
}


PRIORITY = {"affection": 2.2, "sad": 2.0, "complaint": 1.9, "request": 1.5, "greeting": 1.4,
            "praise": 1.3, "feed": 1.2, "farewell": 1.1, "question": 0.9, "chat": 0.5}


def analyze(text: str) -> dict:
    t = (text or "").strip()
    low = t.lower()
    scores = {}
    for intent, words in INTENTS.items():
        hit = sum(1 for w in words if w in low)
        if intent == "question" and ("?" in t or "？" in t or "吗" in t or "呢" in t):
            hit += 1
        if hit:
            scores[intent] = hit
    intent = max(scores, key=lambda k: scores[k] * PRIORITY.get(k, 1.0)) if scores else "chat"
    hidden = [k for k, words in HIDDEN.items() if any(w in t for w in words)]
    urgent = bool(re.search(r"急|马上|立刻|现在|!!|！！", t))
    length = len(t)
    return {
        "intent": intent,
        "intent_scores": scores,
        "hidden": hidden,
        "urgent": urgent,
        "length": length,
        "is_short": length <= 6,
        "has_question": "?" in t or "？" in t or intent == "question",
    }


def intent_label(intent: str) -> str:
    return {
        "greeting": "打招呼", "affection": "表达亲近", "praise": "夸奖", "complaint": "抱怨/攻击",
        "sad": "情绪低落", "question": "提问", "request": "请求帮忙", "farewell": "道别",
        "feed": "吃饭相关", "chat": "日常闲聊",
    }.get(intent, "日常闲聊")
