"""外部设备、API、传感器连接管理。"""
from __future__ import annotations

from core_basic_capability import external_sensor


def state() -> dict:
    return {"connections": external_sensor.connections(), "weather": _last_weather()}


def _last_weather() -> dict:
    from global_base.database.base_db import db
    status = (db.get_kv("external_status") or {}).get("weather") or {}
    return status


def update(payload: dict) -> dict:
    action = payload.get("action")
    key = payload.get("key", "weather")
    if action == "save":
        external_sensor.save(key, payload.get("patch") or {})
    elif action == "test":
        result = external_sensor.test(key)
        return {"ok": True, "test": result, **state()}
    elif action == "refresh":
        result = external_sensor.test(key)
        return {"ok": True, "refresh": result, **state()}
    else:
        return {"ok": False, "error": "未知操作"}
    return {"ok": True, **state()}


def register(api):
    api.add("GET", "/api/external", lambda body, query: {"ok": True, **state()})
    api.add("POST", "/api/external", lambda body, query: update(body))
