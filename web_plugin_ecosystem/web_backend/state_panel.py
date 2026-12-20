"""生命状态面板：情绪/精力/饥饿/睡眠/生物钟。"""
from __future__ import annotations

from global_base.config import config
from life_state_flow.bio_clock_sleep import schedule
from life_state_flow.energy_emotion_flow import life_state
from life_state_flow.hunger_state import foods, STAGES
from life_state_flow import economy
from life_state_flow.virtual_env import mall_activity
from life_state_flow import cycle_state, proactive_contact
from life_state_flow.state_timeline import series
from life_state_flow.energy_emotion_flow import life_state as _life_state


def state_payload() -> dict:
    return {
        "state": life_state.snapshot(),
        "clock": schedule.summary(),
        "config": {
            "sleep": config.get("life.sleep", {}),
            "dream": config.get("life.dream", {}),
            "diary": config.get("life.diary", {}),
            "nap_min_minutes": config.get("life.nap_min_minutes", 30),
            "nap_max_minutes": config.get("life.nap_max_minutes", 120),
            "think": config.get("life.think", {}),
        },
        "foods": foods(),
        "hunger_stages": STAGES,
        "wallet": economy.summary(),
        "mall": mall_activity.status(),
        "cycle": cycle_state.info(),
        "proactive": proactive_contact.status(life_state.snapshot()),
        "relations_strategy": config.get("relations", {}),
    }


def update(payload: dict) -> dict:
    action = payload.get("action", "")
    if action == "feed":
        res = life_state.feed_paid(payload.get("food", "面包"))
        if not res.get("ok"):
            return res
    elif action == "sleep":
        life_state.begin_sleep(payload.get("kind", "night"), payload.get("reason", "手动入睡"))
    elif action == "wake":
        life_state.end_sleep()
    elif action == "nap":
        life_state.begin_nap()
    elif action == "cycle":
        cycle_state.update(payload.get("patch") or {})
    elif action == "set":
        life_state.set_values(energy=payload.get("energy"), hunger=payload.get("hunger"),
                              valence=payload.get("valence"), arousal=payload.get("arousal"))
    else:
        return {"ok": False, "error": "未知操作"}
    return {"ok": True, **state_payload()}


def update_config(payload: dict) -> dict:
    patch = payload.get("patch") or {}
    if "activity" in patch:
        schedule.set_activity_map(patch.pop("activity"))
    if any(k in patch for k in ("sleep", "dream", "diary", "think", "nap_min_minutes", "nap_max_minutes")):
        life_patch = {k: v for k, v in patch.items() if k in ("sleep", "dream", "diary", "think", "nap_min_minutes", "nap_max_minutes")}
        config.update({"life": life_patch})
    return {"ok": True, **state_payload()}


def register(api):
    api.add("GET", "/api/state", lambda body, query: {"ok": True, **state_payload()})
    api.add("POST", "/api/state", lambda body, query: update(body))
    api.add("POST", "/api/state/config", lambda body, query: update_config(body))
    api.add("GET", "/api/state/timeline", lambda body, query: {
        "ok": True, "series": series(int(query.get("minutes", 180)))}, )
    api.add("GET", "/api/proactive", lambda body, query: {
        "ok": True, "status": proactive_contact.status(life_state.snapshot()),
        "relations": config.get("relations", {})})
    api.add("POST", "/api/proactive", lambda body, query: _proactive(body))


def _proactive(body: dict) -> dict:
    action = body.get("action", "save")
    if action == "save":
        if body.get("relations"):
            rel = dict(config.get("relations", {}) or {})
            for session, patch in (body["relations"] or {}).items():
                rel[session] = {**(rel.get(session) or {}), **(patch or {})}
            config.set("relations", rel)
        proactive_contact.update(body.get("patch") or body.get("config") or {})
        return {"ok": True, "status": proactive_contact.status(life_state.snapshot()),
                "relations": config.get("relations", {})}
    if action == "send":
        return {"ok": True, **proactive_contact.send_now(body.get("text", "")),
                "status": proactive_contact.status(life_state.snapshot())}
    if action == "preset":
        proactive_contact.update({"preset": body.get("preset", "自定义")})
        return {"ok": True, "status": proactive_contact.status(life_state.snapshot())}
    return {"ok": False, "error": "未知操作"}
