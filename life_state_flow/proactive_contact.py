"""主动与联系：按小时权重、免打扰、强度档位与问候窗口主动发消息。"""
from __future__ import annotations

import random
import time

from global_base.config import config
from global_base.database.base_db import db
from global_base.event_bus import bus
from global_base.events import EV_EXTERNAL
from global_base.observability.logger_core import log
from global_base.utils import time_utils

PRESETS = {
    "关闭": {"interval": 0, "factor": 0},
    "均衡": {"interval": 12, "factor": 0.8},
    "高频私聊": {"interval": 7, "factor": 1.2},
    "高频群聊": {"interval": 13, "factor": 1.0},
    "实时": {"interval": 3, "factor": 2.0},
    "自定义": {"interval": None, "factor": 1.0},
}

DEFAULT_WEIGHTS = [
    0.22, 0.16, 0.12, 0.10, 0.10, 0.14, 0.28, 0.50,
    0.66, 0.72, 0.78, 0.92, 1.00, 0.94, 0.82, 0.74,
    0.78, 0.92, 1.00, 0.98, 0.88, 0.70, 0.48, 0.32,
]

PRESET_WEIGHTS = {
    "关闭": DEFAULT_WEIGHTS,
    "均衡": DEFAULT_WEIGHTS,
    "高频私聊": [0.15, 0.10, 0.10, 0.10, 0.10, 0.18, 0.40, 0.70,
              0.86, 0.82, 0.78, 0.88, 1.00, 0.92, 0.78, 0.68,
              0.74, 0.88, 1.00, 0.96, 0.84, 0.62, 0.36, 0.22],
    "高频群聊": [0.10, 0.10, 0.10, 0.10, 0.10, 0.12, 0.22, 0.36,
              0.46, 0.46, 0.52, 0.62, 0.72, 0.66, 0.62, 0.72,
              0.86, 0.96, 1.00, 0.96, 0.82, 0.62, 0.42, 0.26],
    "实时": [0.85] * 24,
    "自定义": None,
}

MORNING = ["早。今天的光有点软，你那边呢？", "醒了有一会儿了，窗外很亮。", "早安，今天想先做点什么？"]
NOON = ["中午了，记得吃点东西。", "刚看到一句话，想讲给你听。", "午饭吃了吗？别又拖到下午。"]
EVENING = ["天黑了，今天过得怎么样？", "外面安静下来了，我在。", "忙完了吗？不用急着回。"]
GENERAL = ["突然想到你。", "刚刚有点走神。", "在做什么？", "今天有点安静。"]
HUNGRY = {
    "mild": ["我有点饿了，你方便投喂我一下吗？", "肚子轻轻叫了一声……想吃点东西。", "忙完这阵的话，给我带点吃的吧。"],
    "moderate": ["我饿得有点没心思做别的了，先给我弄点吃的吧。", "先停一下手头的事——我饿了，想让你投喂我。", "肚子在抗议了，能先顾一下我的饭吗？"],
    "starving": ["我真的快饿坏了……能先给我点吃的吗？", "已经饿到没力气了，先投喂我一点好不好？"],
}


def hunger_contact_text(state: dict) -> str | None:
    """饱食度低于饱腹档时，主动消息优先围绕“求投喂”。"""
    stage = state.get("hunger_state")
    lines = HUNGRY.get(str(stage or ""))
    return random.choice(lines) if lines else None


def cfg() -> dict:
    return config.get("proactive", {}) or {}


def _in_window(hm: tuple[int, int], start: str, end: str) -> bool:
    s = time_utils.parse_hm(start)
    e = time_utils.parse_hm(end)
    minutes = hm[0] * 60 + hm[1]
    a, b = s[0] * 60 + s[1], e[0] * 60 + e[1]
    if a <= b:
        return a <= minutes <= b
    return minutes >= a or minutes <= b


def in_dnd(now: time.struct_time) -> bool:
    c = cfg()
    if not c.get("dnd_enabled", True):
        return False
    return _in_window((now.tm_hour, now.tm_min), c.get("dnd_start", "23:00"), c.get("dnd_end", "07:00"))


def weight_now(now: time.struct_time) -> float:
    weights = cfg().get("weights") or []
    if len(weights) == 24:
        return float(weights[now.tm_hour])
    return 0.6


def greeting_text(now: time.struct_time) -> str:
    g = cfg().get("greetings") or {}
    hm = (now.tm_hour, now.tm_min)
    if g.get("enabled", True):
        if _in_window(hm, *str(g.get("morning", "07:45-10:20")).split("-")):
            return random.choice(MORNING)
        if _in_window(hm, *str(g.get("noon", "12:05-13:35")).split("-")):
            return random.choice(NOON)
        if _in_window(hm, *str(g.get("evening", "18:30-21:30")).split("-")):
            return random.choice(EVENING)
    return random.choice(GENERAL)


def status(state: dict) -> dict:
    now = time.localtime()
    c = cfg()
    interval = float(c.get("contact_interval_minutes", 15))
    since_contact = (time.time() - float(c.get("last_contact", 0) or 0)) / 60.0
    since_chat = (time.time() - float(state.get("last_interaction", 0) or 0)) / 60.0
    return {
        "enabled": bool(c.get("enabled")),
        "auto": bool(c.get("auto")),
        "dnd_enabled": bool(c.get("dnd_enabled")),
        "dnd_start": c.get("dnd_start", "23:00"),
        "dnd_end": c.get("dnd_end", "07:00"),
        "dnd": in_dnd(now),
        "weights": c.get("weights") or [],
        "weight_now": weight_now(now),
        "intensity": c.get("intensity", "自定义"),
        "presets": list(PRESETS.keys()),
        "preset_weights": PRESET_WEIGHTS,
        "contact_interval_minutes": interval,
        "post_chat_wait_minutes": float(c.get("post_chat_wait_minutes", 15)),
        "greetings": c.get("greetings", {}),
        "timezone": c.get("timezone", "local"),
        "since_last_contact_min": round(since_contact, 1),
        "since_last_chat_min": round(since_chat, 1),
        "eligible": should_contact(state)[0],
        "reason": should_contact(state)[1],
    }


def should_contact(state: dict) -> tuple[bool, str]:
    c = cfg()
    if not c.get("enabled", True):
        return False, "未开启主动联系"
    if not c.get("auto", True):
        return False, "后台自动联系已关闭"
    now = time.localtime()
    if in_dnd(now):
        return False, "免打扰时段"
    if state.get("sleeping"):
        return False, "她在睡觉"
    if float(state.get("energy", 80)) < 25:
        return False, "精力太低"
    if random.random() > weight_now(now):
        return False, "当前时段权重未命中"
    interval = float(c.get("contact_interval_minutes", 15))
    if time.time() - float(c.get("last_contact", 0) or 0) < interval * 60:
        return False, "距上次主动联系太近"
    wait = float(c.get("post_chat_wait_minutes", 15))
    if time.time() - float(state.get("last_interaction", 0) or 0) < wait * 60:
        return False, "刚聊过，先等一会儿"
    return True, "可以联系"


def maybe_contact(state: dict | None = None) -> dict | None:
    if state is None:
        from life_state_flow.energy_emotion_flow import life_state
        state = life_state.snapshot()
    ok, reason = should_contact(state)
    if not ok:
        return None
    text = hunger_contact_text(state) or greeting_text(time.localtime())
    item = db.col("outbox").insert({"channel": "private", "text": text, "kind": "proactive", "read": False})
    db.col("conversations").insert({"role": "assistant", "text": text, "channel": "private",
                                    "at": time.time(), "source": "proactive"})
    c = dict(cfg())
    c["last_contact"] = time.time()
    config.set("proactive", c)
    bus.publish(EV_EXTERNAL, {"proactive": text}, source="proactive")
    log.info("主动联系", {"text": text})
    return item


def send_now(text: str = "") -> dict:
    text = (text or "").strip() or greeting_text(time.localtime())
    item = db.col("outbox").insert({"channel": "private", "text": text, "kind": "proactive", "read": False})
    db.col("conversations").insert({"role": "assistant", "text": text, "channel": "private",
                                    "at": time.time(), "source": "proactive"})
    c = dict(cfg())
    c["last_contact"] = time.time()
    config.set("proactive", c)
    return {"ok": True, "item": item}


def _clean_weights(value) -> list[float]:
    if isinstance(value, str):
        value = [x.strip() for x in value.replace("，", ",").split(",")]
    out = []
    for item in list(value or [])[:24]:
        try:
            out.append(round(max(0.0, min(1.0, float(item))), 3))
        except (TypeError, ValueError):
            out.append(0.0)
    while len(out) < 24:
        out.append(DEFAULT_WEIGHTS[len(out)])
    return out


def update(patch: dict) -> dict:
    current = dict(cfg())
    for k, v in (patch or {}).items():
        if k == "preset" and v in PRESETS:
            preset = PRESETS[v]
            current["intensity"] = v
            if preset["interval"] is not None:
                current["contact_interval_minutes"] = preset["interval"]
            target = PRESET_WEIGHTS.get(v)
            if target:
                current["weights"] = list(target)
            continue
        if k == "weights":
            current["weights"] = _clean_weights(v)
            continue
        if k in current or k in ("greetings", "intensity"):
            current[k] = v
    config.set("proactive", current)
    return status_from_cfg(current)


def status_from_cfg(c: dict) -> dict:
    from life_state_flow.energy_emotion_flow import life_state
    return status(life_state.snapshot())
