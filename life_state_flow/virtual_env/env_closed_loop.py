"""环境 ↔ 事件 ↔ 情绪 ↔ 思维 双向闭环。"""
from __future__ import annotations

import time

from global_base.config import config
from global_base.database.base_db import db
from global_base.event_bus import bus
from global_base.events import EV_ENV_CHANGED, EV_MEMORY_CREATED, EV_USER_MESSAGE

from . import env_sim

_installed = False


def install() -> None:
    """把环境效应挂到事件总线上（幂等）。"""
    global _installed
    if _installed:
        return
    _installed = True

    def on_message(event):
        env = env_sim.current()
        if env.get("weather") in ("rain", "snow"):
            log(f"下雨天收到消息，{env.get('scene_name')}里显得安静了一点")
        db.col("env_events").insert({"text": "有消息进来，环境光线轻微波动", "at": time.time(), "kind": "message"})

    def on_memory(event):
        db.col("env_events").insert({"text": f"想起了一段记忆：{event.payload.get('text', '')[:20]}", "at": time.time(), "kind": "memory"})

    bus.subscribe(EV_USER_MESSAGE, on_message)
    bus.subscribe(EV_MEMORY_CREATED, on_memory)


def log(text: str) -> dict:
    item = db.col("env_events").insert({"text": text, "at": time.time(), "kind": "loop"})
    bus.publish(EV_ENV_CHANGED, {"event": text}, source="env_loop")
    return item


def tick() -> None:
    """环境对情绪的反作用（低频，由心跳调用）。"""
    env = env_sim.current()
    try:
        from core_basic_capability.emotion_system import emotion_perceive
        from life_state_flow.energy_emotion_flow import life_state
    except Exception:
        return
    weather = env.get("weather")
    if weather in ("rain", "snow", "fog"):
        e = emotion_perceive.perceive_event("rain")
        life_state.shift_emotion(e["dv"], e["da"], "env_tick")
    elif weather == "clear":
        e = emotion_perceive.perceive_event("sunny")
        life_state.shift_emotion(e["dv"], e["da"], "env_tick")


def behavior_affect(action: str) -> None:
    """角色行为主动改变环境属性。"""
    if action == "sleep":
        env_sim.save_config({"light": 0.25})
        log("把灯调暗了，房间安静下来")
    elif action == "wake":
        env_sim.save_config({"light": 0.75})
        log("拉开窗帘，光线回到房间里")
    elif action == "rain":
        env_sim.save_config({"weather": "rain"})
        log("窗外开始下雨")
