"""商场场景事件与独立饱食度结算。

规则来自补充文档：
- 高能耗事件（移动/试玩/逛展）：事件持续时间每分钟扣 0.3 饱食度。
- 低能耗事件（看电影）：每分钟扣 0.1 饱食度。
- 恢复事件：吃饭 +30~50，喝奶茶/吃小吃 +10~15。
- 场景切换时不做额外扣除或补充。
补充文档未给出事件触发频率与时长，这里采用可配置的随机调度，
并允许 WebUI 通过 `/api/env/mall/event` 手动触发。
"""
from __future__ import annotations

import random
import threading
import time

from global_base.config import config
from global_base.database.base_db import db
from global_base.observability.logger_core import log
from life_state_flow import hunger_state

KV_KEY = "mall_activity_state"
_LOCK = threading.RLock()
DEFAULT_AUTO = True
DEFAULT_MIN_GAP_MIN = 15
DEFAULT_MAX_GAP_MIN = 35


def _life():
    from life_state_flow.energy_emotion_flow import life_state
    return life_state


def _scene() -> str:
    try:
        from life_state_flow.virtual_env import env_sim
        return env_sim.config_state().get("scene", "home")
    except Exception:
        return "home"


def _state() -> dict:
    raw = db.get_kv(KV_KEY) or {}
    return {"next_at": float(raw.get("next_at") or 0), "history": list(raw.get("history") or [])[-40:]}


def _save(state: dict) -> None:
    db.set_kv(KV_KEY, state)


def _meta(event: str) -> dict | None:
    return hunger_state.MALL_EVENT_EFFECTS.get(event)


def perform(event: str, minutes: float | None = None, now: float | None = None,
            auto: bool = False) -> dict:
    """执行一次商场事件，返回饱食度变化结果。"""
    event = str(event or "").strip()
    meta = _meta(event)
    if not meta:
        return {"ok": False, "error": "未知的商场事件"}
    if _scene() != "mall":
        return {"ok": False, "error": "当前不在商场"}
    now = time.time() if now is None else float(now)
    msgs = []
    if meta["kind"] == "recover":
        lo, hi = meta["gain"]
        gain = random.uniform(lo, hi)
        res = _life().restore_satiety(gain, f"商场事件：{meta['name']}")
        detail = f"恢复了 {res['delta']:.1f} 点饱食度"
        amount = res["delta"]
    else:
        low, high = meta["minutes"]
        minutes = random.uniform(low, high) if minutes is None else float(minutes)
        minutes = max(1.0, min(float(high), minutes))
        rate = float(meta["satiety_per_min"])
        res = _life().adjust_satiety(-rate * minutes, f"商场事件：{meta['name']}", event=event)
        amount = res["delta"]
        detail = f"{minutes:.1f} 分钟，扣除 {abs(amount):.2f} 点饱食度"
    try:
        from life_state_flow.virtual_env import env_sim
        env_sim.log_event(f"商场：{meta['name']}（{detail}）")
    except Exception:
        pass
    msgs.append(detail)
    state = _state()
    state["history"].append({"at": now, "event": event, "name": meta["name"],
                             "delta": amount, "auto": auto, "detail": detail})
    state["history"] = state["history"][-40:]
    _save(state)
    log.info("商场事件", {"event": event, "delta": amount, "auto": auto})
    return {"ok": True, "event": event, "name": meta["name"], "delta": amount,
            "detail": detail, "state": _life().snapshot(), "auto": auto}


def _choose_event(satiety_value: float) -> str:
    recover = ["meal", "milk_tea", "snack"]
    high = ["move", "play", "exhibit"]
    if satiety_value < 45 and random.random() < 0.75:
        return random.choice(recover)
    if satiety_value > 95:
        return random.choice(high + ["movie"])
    if random.random() < 0.22:
        return random.choice(recover)
    if random.random() < 0.32:
        return "movie"
    return random.choice(high)


def tick(now: float | None = None) -> dict | None:
    """生命心跳每分钟调用：在商场内按随机间隔生成事件。"""
    if not bool(config.get("env.mall_event_auto", DEFAULT_AUTO)):
        return None
    if _scene() != "mall":
        return None
    now = time.time() if now is None else float(now)
    with _LOCK:
        state = _state()
        if not state["next_at"]:
            state["next_at"] = now + random.uniform(
                float(config.get("env.mall_event_min_gap_min", DEFAULT_MIN_GAP_MIN)),
                float(config.get("env.mall_event_max_gap_min", DEFAULT_MAX_GAP_MIN))) * 60
            _save(state)
            return None
        if now < state["next_at"]:
            return None
        snap = _life().snapshot()
        event = _choose_event(float(snap.get("satiety", 100)))
        result = perform(event, now=now, auto=True)
        state = _state()
        gap = random.uniform(
            float(config.get("env.mall_event_min_gap_min", DEFAULT_MIN_GAP_MIN)),
            float(config.get("env.mall_event_max_gap_min", DEFAULT_MAX_GAP_MIN)))
        state["next_at"] = now + gap * 60
        _save(state)
        return result


def status() -> dict:
    return {
        "scene": _scene(),
        "auto": bool(config.get("env.mall_event_auto", DEFAULT_AUTO)),
        "next_at": _state().get("next_at"),
        "events": [
            {"id": k, "name": v["name"], "kind": v["kind"],
             "satiety_per_min": v.get("satiety_per_min"),
             "minutes": v.get("minutes"), "gain": v.get("gain")}
            for k, v in hunger_state.MALL_EVENT_EFFECTS.items()
        ],
        "history": _state().get("history", [])[-12:],
    }


def reset() -> None:
    db.set_kv(KV_KEY, {"next_at": 0, "history": []})


__all__ = ["perform", "tick", "status", "reset"]
