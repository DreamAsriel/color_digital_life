"""虚拟场景仿真：环境参数模拟与状态派生。"""
from __future__ import annotations

import colorsys
import time

from global_base.config import config
from global_base.database.base_db import db
from global_base.event_bus import bus
from global_base.events import EV_ENV_CHANGED
from global_base.observability.logger_core import log

SCENES = [
    {"id": "home", "name": "家", "desc": "暖光、旧沙发、窗外的树影", "palette": ["#2a2438", "#4a3b5c", "#ffd479"]},
    {"id": "school", "name": "学校", "desc": "走廊尽头的窗、粉笔灰、下课铃", "palette": ["#1d2433", "#33405c", "#bcd4ff"]},
    {"id": "mall", "name": "商场", "desc": "冷白灯、播报声、玻璃反光", "palette": ["#1a1f2b", "#2c3850", "#9fe3ff"]},
    {"id": "cafe", "name": "咖啡馆", "desc": "磨豆声、木质吧台、午后光斑", "palette": ["#241d1a", "#4a382c", "#ffc78a"]},
    {"id": "park", "name": "公园", "desc": "草地、长椅、风穿过树", "palette": ["#131f1a", "#2b4436", "#b9ffcf"]},
    {"id": "night_street", "name": "夜晚街道", "desc": "路灯、便利店、偶尔的车", "palette": ["#0c101c", "#1b2438", "#8fb8ff"]},
]
SCENE_MAP = {s["id"]: s for s in SCENES}
WEATHERS = ["clear", "cloudy", "rain", "snow", "fog", "starry"]

DEFAULTS = {"scene": "home", "bind_state": True, "lock_daytime": False,
            "light": 0.7, "temperature": 0.5, "particles": 0.4, "weather": "clear", "time_scale": 1.0,
            "rotation_enabled": False}


def scene_name(sid: str) -> str:
    return SCENE_MAP.get(sid, SCENE_MAP["home"])["name"]


def scenes() -> list[dict]:
    return SCENES


def config_state() -> dict:
    saved = db.get_kv("env_config") or {}
    merged = dict(DEFAULTS)
    merged.update(config.get("env", {}) or {})
    merged.update(saved)
    return merged


def save_config(patch: dict) -> dict:
    current = config_state()
    current.update({k: v for k, v in (patch or {}).items() if k in DEFAULTS})
    db.set_kv("env_config", current)
    bus.publish(EV_ENV_CHANGED, {"config": current}, source="env")
    return current


def _emotion_tint(emotion: str) -> str:
    return {"开心": "#ffb45c", "兴奋": "#ff8a5c", "温柔": "#ff9ec7", "平静": "#7fa8ff",
            "疲惫": "#5a6478", "困倦": "#4d566b", "低落": "#4a5a80", "烦躁": "#c4644f",
            "委屈": "#8a6fb0", "害羞": "#d98aa8"}.get(emotion, "#7fa8ff")


def current(state: dict | None = None) -> dict:
    cfg = config_state()
    events = db.col("env_events").all()[-8:][::-1]
    state = state or _life_snapshot()
    energy = float(state.get("energy", 80))
    emotion = state.get("emotion", "平静")
    light = cfg["light"]
    tint = _emotion_tint(emotion)
    if cfg["bind_state"]:
        light = max(0.15, min(1.0, light * (0.55 + energy / 200.0)))
    try:
        from global_base.utils import time_utils
        hour = time_utils.now().hour
    except Exception:
        hour = time.localtime().tm_hour
    if not cfg["lock_daytime"]:
        daylight = 0.35 + 0.65 * max(0.0, min(1.0, (1 - abs(hour - 13) / 12.0)))
        light = max(0.1, min(1.0, light * (0.6 + daylight * 0.7)))
    return {
        "scene": cfg["scene"],
        "scene_name": scene_name(cfg["scene"]),
        "scene_desc": SCENE_MAP.get(cfg["scene"], SCENE_MAP["home"])["desc"],
        "palette": SCENE_MAP.get(cfg["scene"], SCENE_MAP["home"])["palette"],
        "bind_state": cfg["bind_state"],
        "lock_daytime": cfg["lock_daytime"],
        "light": round(light, 3),
        "temperature": cfg["temperature"],
        "particles": cfg["particles"],
        "weather": cfg["weather"],
        "tint": tint,
        "emotion": emotion,
        "energy": energy,
        "synced": cfg["bind_state"],
        "events": [{"t": e.get("at"), "text": e.get("text", "")} for e in events],
        "updated_at": time.time(),
    }


def _life_snapshot() -> dict:
    try:
        from life_state_flow.energy_emotion_flow import life_state
        return life_state.snapshot()
    except Exception:
        return {"energy": 80, "emotion": "平静"}


def set_scene(sid: str) -> dict:
    if sid not in SCENE_MAP:
        raise ValueError("未知场景")
    old = config_state().get("scene", "home")
    save_config({"scene": sid})
    log_event(f"场景切换到「{SCENE_MAP[sid]['name']}」")
    try:
        from global_base.lifecycle_hooks import hooks
        hooks.emit("on_environment_changed", {
            "from": old, "to": sid, "scene": sid, "rule": "manual_or_rotation",
            "manual": not config_state().get("rotation_enabled", False), "at": time.time(),
        })
    except Exception:
        pass
    return current()


def log_event(text: str) -> dict:
    item = db.col("env_events").insert({"text": text, "at": time.time()})
    return item


def inject(kind: str) -> dict:
    mapping = {
        "rain": ("下起了雨，窗户上开始有水痕", "rain"),
        "snow": ("外面飘起了雪", "snow"),
        "thunder": ("远处有雷声", "rain"),
        "sunset": ("光线变成了暖橘色", None),
        "star": ("天花板上有细碎的光在动", "starry"),
        "knock": ("门口好像有动静", None),
    }
    text, weather = mapping.get(kind, (f"发生了环境事件：{kind}", None))
    if weather:
        save_config({"weather": weather})
    log_event(text)
    try:
        from core_basic_capability.emotion_system import emotion_perceive
        from life_state_flow.energy_emotion_flow import life_state
        e = emotion_perceive.perceive_event("env_event")
        life_state.shift_emotion(e["dv"], e["da"], "env")
    except Exception:
        pass
    bus.publish(EV_ENV_CHANGED, {"event": text}, source="env")
    return current()


def snapshot() -> dict:
    snap = {"state": current(), "at": time.time(), "life": _life_snapshot()}
    db.col("env_snapshots").insert(snap)
    return snap


def snapshots(limit: int = 12) -> list[dict]:
    return db.col("env_snapshots").all()[-limit:][::-1]

# ---------------------------------------------------------------------------
# 房间布局（等距 2.5D 编辑器数据）：家具目录 + 每个场景的默认摆法
# ---------------------------------------------------------------------------
FURNITURE = [
    {"type": "bed", "name": "床", "w": 2, "h": 2, "color": "#cdd9f2", "style": "soft"},
    {"type": "sofa", "name": "沙发", "w": 3, "h": 1, "color": "#dcc8ea", "style": "soft"},
    {"type": "table", "name": "茶几", "w": 2, "h": 2, "color": "#e6c9a8", "style": "wood"},
    {"type": "desk", "name": "书桌", "w": 2, "h": 1, "color": "#e0c39a", "style": "wood"},
    {"type": "chair", "name": "椅子", "w": 1, "h": 1, "color": "#c9a47c", "style": "wood"},
    {"type": "shelf", "name": "货架", "w": 1, "h": 3, "color": "#d9b98a", "style": "wood"},
    {"type": "bookshelf", "name": "书架", "w": 2, "h": 2, "color": "#c8a273", "style": "wood"},
    {"type": "counter", "name": "柜台", "w": 3, "h": 1, "color": "#e8cba8", "style": "wood"},
    {"type": "fridge", "name": "冰箱", "w": 1, "h": 2, "color": "#cfe3d4", "style": "metal"},
    {"type": "stove", "name": "灶台", "w": 2, "h": 1, "color": "#d8dde2", "style": "metal"},
    {"type": "sink", "name": "水槽", "w": 2, "h": 1, "color": "#cfd8e8", "style": "metal"},
    {"type": "machine", "name": "咖啡机", "w": 1, "h": 1, "color": "#c0c6d4", "style": "metal"},
    {"type": "blackboard", "name": "黑板", "w": 3, "h": 1, "color": "#3f6b57", "style": "board"},
    {"type": "board", "name": "公告板", "w": 2, "h": 1, "color": "#b8d8c8", "style": "board"},
    {"type": "window", "name": "窗", "w": 2, "h": 1, "color": "#a9d8f0", "style": "glass"},
    {"type": "plant", "name": "绿植", "w": 1, "h": 1, "color": "#8fce8f", "style": "plant"},
    {"type": "lamp", "name": "落地灯", "w": 1, "h": 1, "color": "#ffd479", "style": "light"},
    {"type": "rug", "name": "地毯", "w": 3, "h": 2, "color": "#f0d9c8", "style": "flat"},
    {"type": "tv", "name": "电视", "w": 2, "h": 1, "color": "#55607a", "style": "metal"},
    {"type": "escalator", "name": "扶梯", "w": 2, "h": 3, "color": "#cfd3da", "style": "metal"},
    {"type": "sign", "name": "指示牌", "w": 1, "h": 1, "color": "#ffb7c5", "style": "board"},
    {"type": "track", "name": "操场跑道", "w": 4, "h": 3, "color": "#e88a6a", "style": "flat"},
]
FURNITURE_MAP = {f["type"]: f for f in FURNITURE}
ROOM = {"cols": 14, "rows": 10}

DEFAULT_LAYOUTS = {
    "home": [
        {"type": "rug", "x": 4, "y": 5, "rot": 0},
        {"type": "sofa", "x": 3, "y": 4, "rot": 0},
        {"type": "table", "x": 5, "y": 5, "rot": 0},
        {"type": "window", "x": 1, "y": 0, "rot": 0},
        {"type": "fridge", "x": 8, "y": 0, "rot": 0},
        {"type": "sink", "x": 9, "y": 2, "rot": 0},
        {"type": "stove", "x": 9, "y": 3, "rot": 0},
        {"type": "counter", "x": 11, "y": 4, "rot": 0},
        {"type": "desk", "x": 9, "y": 6, "rot": 0},
        {"type": "chair", "x": 9, "y": 7, "rot": 0},
        {"type": "plant", "x": 12, "y": 7, "rot": 0},
        {"type": "plant", "x": 6, "y": 0, "rot": 0},
        {"type": "lamp", "x": 2, "y": 7, "rot": 0},
    ],
    "school": [
        {"type": "blackboard", "x": 2, "y": 0, "rot": 0},
        {"type": "desk", "x": 2, "y": 2, "rot": 0},
        {"type": "chair", "x": 2, "y": 3, "rot": 0},
        {"type": "desk", "x": 4, "y": 2, "rot": 0},
        {"type": "chair", "x": 4, "y": 3, "rot": 0},
        {"type": "desk", "x": 6, "y": 2, "rot": 0},
        {"type": "chair", "x": 6, "y": 3, "rot": 0},
        {"type": "bookshelf", "x": 9, "y": 0, "rot": 0},
        {"type": "bookshelf", "x": 11, "y": 0, "rot": 0},
        {"type": "track", "x": 4, "y": 5, "rot": 0},
        {"type": "plant", "x": 12, "y": 5, "rot": 0},
        {"type": "window", "x": 11, "y": 2, "rot": 0},
    ],
    "mall": [
        {"type": "shelf", "x": 1, "y": 1, "rot": 0},
        {"type": "shelf", "x": 1, "y": 3, "rot": 0},
        {"type": "counter", "x": 5, "y": 1, "rot": 0},
        {"type": "machine", "x": 8, "y": 1, "rot": 0},
        {"type": "escalator", "x": 6, "y": 4, "rot": 0},
        {"type": "table", "x": 10, "y": 5, "rot": 0},
        {"type": "chair", "x": 10, "y": 7, "rot": 0},
        {"type": "sign", "x": 3, "y": 6, "rot": 0},
        {"type": "plant", "x": 12, "y": 2, "rot": 0},
        {"type": "plant", "x": 12, "y": 6, "rot": 0},
        {"type": "window", "x": 9, "y": 0, "rot": 0},
    ],
    "cafe": [
        {"type": "counter", "x": 2, "y": 1, "rot": 0},
        {"type": "machine", "x": 4, "y": 2, "rot": 0},
        {"type": "table", "x": 6, "y": 4, "rot": 0},
        {"type": "chair", "x": 6, "y": 5, "rot": 0},
        {"type": "table", "x": 9, "y": 4, "rot": 0},
        {"type": "chair", "x": 9, "y": 5, "rot": 0},
        {"type": "plant", "x": 12, "y": 1, "rot": 0},
        {"type": "lamp", "x": 12, "y": 6, "rot": 0},
    ],
    "park": [
        {"type": "plant", "x": 2, "y": 2, "rot": 0},
        {"type": "plant", "x": 3, "y": 6, "rot": 0},
        {"type": "plant", "x": 9, "y": 2, "rot": 0},
        {"type": "plant", "x": 11, "y": 7, "rot": 0},
        {"type": "table", "x": 5, "y": 4, "rot": 0},
        {"type": "chair", "x": 5, "y": 5, "rot": 0},
        {"type": "lamp", "x": 1, "y": 8, "rot": 0},
    ],
    "night_street": [
        {"type": "lamp", "x": 1, "y": 1, "rot": 0},
        {"type": "lamp", "x": 11, "y": 1, "rot": 0},
        {"type": "counter", "x": 2, "y": 5, "rot": 0},
        {"type": "machine", "x": 4, "y": 6, "rot": 0},
        {"type": "sign", "x": 7, "y": 4, "rot": 0},
        {"type": "plant", "x": 10, "y": 7, "rot": 0},
    ],
}


def catalog() -> dict:
    return {"furniture": FURNITURE, "room": ROOM}


def layout(scene: str | None = None) -> list[dict]:
    scene = scene or config_state().get("scene", "home")
    saved = db.get_kv("env_layouts") or {}
    items = saved.get(scene)
    if isinstance(items, list):
        return items
    return [dict(i) for i in DEFAULT_LAYOUTS.get(scene, DEFAULT_LAYOUTS["home"])]


def save_layout(scene: str, items: list[dict]) -> dict:
    clean = []
    for it in (items or [])[:80]:
        if not isinstance(it, dict) or it.get("type") not in FURNITURE_MAP:
            continue
        clean.append({
            "type": it["type"],
            "x": max(0, min(ROOM["cols"] - 1, int(it.get("x", 0)))),
            "y": max(0, min(ROOM["rows"] - 1, int(it.get("y", 0)))),
            "rot": int(it.get("rot", 0)) % 4,
        })
    saved = db.get_kv("env_layouts") or {}
    saved[scene] = clean
    db.set_kv("env_layouts", saved)
    log_event(f"{scene_name(scene)} 的布置更新了（{len(clean)} 件家具）")
    return {"scene": scene, "items": clean}


def reset_layout(scene: str) -> dict:
    saved = db.get_kv("env_layouts") or {}
    saved.pop(scene, None)
    db.set_kv("env_layouts", saved)
    return {"scene": scene, "items": layout(scene)}