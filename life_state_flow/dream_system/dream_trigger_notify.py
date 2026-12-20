"""噩梦惊醒后主动发消息。"""
from __future__ import annotations

import random

from global_base.config import config
from global_base.database.base_db import db

MESSAGES = [
    "……我刚做了个噩梦，醒了。你在吗？",
    "呜，梦到很糟糕的东西，有点不敢闭眼了。",
    "刚刚惊醒，心跳好快。能陪我说两句话吗？",
    "我梦见找不到你了，醒过来还是有点难受。",
]


def should_notify() -> bool:
    return random.random() < float(config.get("life.dream.notify_probability", 0.20))


def notify(state, dream_text: str = "") -> dict | None:
    if not should_notify():
        return None
    text = random.choice(MESSAGES)
    item = db.col("outbox").insert({
        "channel": "private",
        "text": text,
        "kind": "nightmare",
        "read": False,
        "extra": {"dream": dream_text},
    })
    state.last_nightmare_notice = item["id"]
    return item
