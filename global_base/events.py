"""事件定义：消息、环境变更、状态更新、记忆创建等。"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class Event:
    type: str
    payload: dict[str, Any] = field(default_factory=dict)
    source: str = "system"
    ts: float = 0.0


EV_USER_MESSAGE = "user.message"
EV_AI_REPLY = "ai.reply"
EV_STATE_UPDATE = "state.update"
EV_MEMORY_CREATED = "memory.created"
EV_MEMORY_RECALLED = "memory.recalled"
EV_ENV_CHANGED = "env.changed"
EV_EMOTION_SHIFT = "emotion.shift"
EV_THINK = "think.thought"
EV_DREAM = "dream.happened"
EV_SLEEP = "sleep.changed"
EV_DIARY = "diary.created"
EV_HUNGER = "hunger.changed"
EV_PLATFORM_MSG = "platform.message"
EV_EXTERNAL = "external.data"
EV_LOG = "log.line"
EV_TICK = "life.tick"
EV_BACKUP = "system.backup"
