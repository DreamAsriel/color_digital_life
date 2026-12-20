"""思维 & 决策可视化、潜意识调试。"""
from __future__ import annotations

from global_base.database.base_db import db

from core_basic_capability.decision_system import subconscious_logic
from core_basic_capability.think_engine import think_output_ctrl


def state() -> dict:
    return {
        "records": think_output_ctrl.records(60),
        "settings": think_output_ctrl.settings(),
        "subconscious": subconscious_logic.profile(),
        "stats": {"count": len(db.col("thoughts").all())},
    }


def update(payload: dict) -> dict:
    action = payload.get("action")
    if action == "run":
        record = think_output_ctrl.think("manual", payload.get("scenario", "手动触发的一次思考"))
        return {"ok": True, "record": record, **state()}
    if action == "save_settings":
        think_output_ctrl.settings(payload.get("settings") or {})
        return {"ok": True, **state()}
    if action == "save_subconscious":
        subconscious_logic.save(payload.get("subconscious") or {})
        return {"ok": True, **state()}
    if action == "clear":
        db.col("thoughts").replace_all([])
        return {"ok": True, **state()}
    return {"ok": False, "error": "未知操作"}


def register(api):
    api.add("GET", "/api/think", lambda body, query: {"ok": True, **state()})
    api.add("POST", "/api/think", lambda body, query: update(body))
