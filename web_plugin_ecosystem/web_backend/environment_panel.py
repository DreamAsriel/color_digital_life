"""环境面板：虚拟环境状态、房间布置与配置。"""
from __future__ import annotations

from life_state_flow.virtual_env import env_rotation, env_sim, mall_activity

from . import env_render


def state() -> dict:
    if not env_rotation.enabled() and env_sim.config_state().get("scene", "home") != "home":
        env_rotation.tick()
    scene = env_sim.config_state().get("scene", "home")
    return {
        "scenes": env_sim.scenes(),
        "config": env_sim.config_state(),
        "state": env_sim.current(),
        "layout": env_sim.layout(scene),
        "catalog": env_sim.catalog(),
        "snapshots": [{"at": s.get("at")} for s in env_sim.snapshots(8)],
        "rotation": env_rotation.status(),
        "mall": mall_activity.status(),
    }


def update(payload: dict) -> dict:
    action = payload.get("action")
    if action == "config":
        patch = payload.get("patch") or {}
        if "rotation_enabled" in patch:
            env_rotation.set_enabled(bool(patch.get("rotation_enabled")))
            patch = {k: v for k, v in patch.items() if k != "rotation_enabled"}
        if patch:
            env_sim.save_config(patch)
    elif action == "rotation":
        env_rotation.set_enabled(bool(payload.get("enabled", False)))
    elif action == "rotation_tick":
        env_rotation.tick()
    elif action == "scene":
        target = payload.get("scene", "home")
        if not env_rotation.enabled() and target != "home":
            return {"ok": False, "error": "环境轮转未开启，当前只能停留在主环境（家）"}
        try:
            env_sim.set_scene(target)
        except ValueError as exc:
            return {"ok": False, "error": str(exc)}
    elif action == "snapshot":
        env_sim.snapshot()
    elif action == "inject":
        env_sim.inject(payload.get("kind", "knock"))
    elif action == "mall_event":
        res = mall_activity.perform(payload.get("event", "move"), payload.get("minutes"))
        if not res.get("ok"):
            return res
    elif action == "bind":
        env_sim.save_config({"bind_state": bool(payload.get("enabled", True))})
    elif action == "layout_save":
        env_sim.save_layout(payload.get("scene", env_sim.config_state().get("scene", "home")),
                            payload.get("items") or [])
    elif action == "layout_reset":
        env_sim.reset_layout(payload.get("scene", env_sim.config_state().get("scene", "home")))
    else:
        return {"ok": False, "error": "未知操作"}
    return {"ok": True, **state()}


def register(api):
    api.add("GET", "/api/env", lambda body, query: {"ok": True, **state()})
    api.add("POST", "/api/env", lambda body, query: update(body))
