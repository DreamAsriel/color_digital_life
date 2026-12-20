"""学习面板：知识库管理、掌握度、训练可视化。"""
from __future__ import annotations

from core_basic_capability import learning_knows


def state() -> dict:
    return {"items": learning_knows.all_items(), "stats": learning_knows.stats()}


def update(payload: dict) -> dict:
    action = payload.get("action")
    if action == "add":
        learning_knows.add(payload.get("title", ""), payload.get("content", ""),
                           payload.get("category", "通用"), payload.get("tags"))
    elif action == "update":
        item = payload.get("item") or {}
        if item.get("id"):
            learning_knows.update(item["id"], {k: v for k, v in item.items() if k != "id"})
    elif action == "delete":
        learning_knows.delete(payload.get("id", ""))
    elif action == "import":
        return {"ok": True, "result": learning_knows.bulk_import(payload.get("text", "")), **state()}
    elif action == "test":
        hits = learning_knows.relate(payload.get("text", ""), limit=3)
        return {"ok": True, "hits": hits, **state()}
    else:
        return {"ok": False, "error": "未知操作"}
    return {"ok": True, **state()}


def register(api):
    api.add("GET", "/api/learning", lambda body, query: {"ok": True, **state()})
    api.add("POST", "/api/learning", lambda body, query: update(body))
