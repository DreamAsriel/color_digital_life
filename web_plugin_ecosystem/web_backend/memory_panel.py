"""记忆管理：星图、检索、编辑、优先级、维护。"""
from __future__ import annotations

from global_base.database.base_db import db
from global_base.utils import llm_client

from core_basic_capability.memory_system import embedding_rerank, memory_classify, memory_index, memory_lifecycle


def items(q: str = "", limit: int = 200, category: str = "") -> dict:
    rows = db.col("memories").all()[::-1]
    if category:
        rows = [r for r in rows if r.get("category") == category]
    if q:
        ql = q.lower()
        rows = [r for r in rows if ql in (r.get("text", "") or "").lower()]
    rows = rows[: int(limit)]
    for r in rows:
        r["weight"] = memory_classify.decay_weight(r)
    archive = db.col("memory_archive").all()
    return {
        "items": rows,
        "stats": {"count": len(rows), "core": sum(1 for r in rows if r["weight"] >= 0.8),
                  "archived": len(archive), "categories": {
                      c: sum(1 for r in rows if r.get("category") == c) for c in memory_classify.CATEGORIES}},
    }


def update(payload: dict) -> dict:
    action = payload.get("action")
    if action == "add":
        text = (payload.get("text") or "").strip()
        if not text:
            return {"ok": False, "error": "内容为空"}
        embedding_rerank.add(text, kind=payload.get("category", ""),
                             importance=payload.get("importance"),
                             valence=payload.get("valence"),
                             tags=payload.get("tags"), isolation=payload.get("isolation"))
    elif action == "update":
        item = payload.get("item") or {}
        if item.get("id"):
            patch = {k: v for k, v in item.items() if k != "id"}
            if "text" in patch and patch["text"]:
                patch["vector"] = llm_client.local_embed(patch["text"])
            db.col("memories").update(item["id"], patch)
    elif action == "delete":
        db.col("memories").delete(payload.get("id", ""))
    else:
        return {"ok": False, "error": "未知操作"}
    return {"ok": True, **items()}


def detail(memory_id: str) -> dict:
    return {"ok": True, **memory_index.neighborhood(memory_id)}


def maintain(payload: dict) -> dict:
    action = payload.get("action")
    if action == "sweep":
        result = memory_lifecycle.sweep()
    elif action == "consolidate":
        result = memory_lifecycle.consolidate()
    elif action == "conflicts":
        result = {"conflicts": memory_lifecycle.conflicts()}
    elif action == "link":
        result = {"linked": memory_index.link_memories()}
    else:
        return {"ok": False, "error": "未知操作"}
    return {"ok": True, "result": result}


def register(api):
    api.add("GET", "/api/memories", lambda body, query: {"ok": True, **items(
        query.get("q", ""), int(query.get("limit", 200)), query.get("category", ""))})
    api.add("POST", "/api/memories", lambda body, query: update(body))
    api.add("GET", "/api/memories/star", lambda body, query: {"ok": True, **memory_index.star_map()})
    api.add("GET", "/api/memories/timeline", lambda body, query: {"ok": True, "items": memory_index.timeline()})
    api.add("GET", "/api/memories/detail", lambda body, query: detail(query.get("id", "")))
    api.add("POST", "/api/memories/maintain", lambda body, query: maintain(body))
