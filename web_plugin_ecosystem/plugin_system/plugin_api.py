"""对外开放插件开发接口。"""
from __future__ import annotations

from global_base.config import config
from global_base.database.base_db import db
from global_base.event_bus import bus
from global_base.events import Event
from global_base.observability.logger_core import log

__all__ = ["config", "db", "bus", "log", "publish", "send_message", "remember"]


def publish(event_type: str, payload: dict | None = None) -> None:
    bus.publish(Event(event_type, payload or {}, source="plugin"))


def send_message(text: str, channel: str = "private") -> dict:
    """向聊天通道注入一条主动消息（会出现在 outbox 与对话记录里）。"""
    item = db.col("outbox").insert({"channel": channel, "text": text, "kind": "plugin", "read": False})
    db.col("conversations").insert({"role": "assistant", "text": text, "channel": channel,
                                    "at": __import__("time").time(), "source": "plugin"})
    return item


def remember(text: str, **kwargs) -> dict:
    from core_basic_capability.memory_system import embedding_rerank
    return embedding_rerank.add(text, **kwargs)
