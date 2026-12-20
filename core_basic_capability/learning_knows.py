"""自主学习、知识库导入、知识沉淀。"""
from __future__ import annotations

import time

from global_base.config import config
from global_base.database.base_db import db
from global_base.observability.logger_core import log


def all_items() -> list[dict]:
    return db.col("knowledge").all()[::-1]


def stats() -> dict:
    items = db.col("knowledge").all()
    if not items:
        return {"count": 0, "avg_mastery": 0, "top": []}
    avg = sum(float(i.get("mastery", 0)) for i in items) / len(items)
    top = sorted(items, key=lambda i: float(i.get("mastery", 0)), reverse=True)[:3]
    return {"count": len(items), "avg_mastery": round(avg, 3),
            "top": [{"title": t.get("title"), "mastery": t.get("mastery")} for t in top]}


def add(title: str, content: str, category: str = "通用", tags: list[str] | None = None) -> dict:
    item = db.col("knowledge").insert({
        "title": (title or content[:20]).strip(),
        "content": content.strip(),
        "category": category,
        "tags": tags or [],
        "mastery": 0.15,
        "hits": 0,
        "created_at": time.time(),
    })
    log.info("知识入库", {"title": item["title"]})
    return item


def update(item_id: str, patch: dict) -> dict | None:
    return db.col("knowledge").update(item_id, patch)


def delete(item_id: str) -> bool:
    return db.col("knowledge").delete(item_id)


def search(q: str) -> list[dict]:
    q = (q or "").lower()
    if not q:
        return all_items()
    return [i for i in all_items() if q in (i.get("title", "") + i.get("content", "")).lower()]


def touch(item_id: str) -> None:
    item = db.col("knowledge").get(item_id)
    if not item:
        return
    hits = int(item.get("hits", 0)) + 1
    mastery = min(1.0, float(item.get("mastery", 0.15)) + 0.04)
    db.col("knowledge").update(item_id, {"hits": hits, "mastery": mastery, "last_hit": time.time()})


def relate(text: str, limit: int = 3) -> list[dict]:
    """对话时挑选相关知识（优先高掌握度 + 关键词命中）。"""
    items = db.col("knowledge").all()
    scored = []
    for i in items:
        content = i.get("content", "")
        overlap = sum(1 for ch in set(text) if ch in content and ch.strip())
        if overlap:
            scored.append((overlap + float(i.get("mastery", 0)) * 4, i))
    scored.sort(key=lambda x: x[0], reverse=True)
    return [i for _s, i in scored[:limit]]


def bulk_import(text: str, category: str = "导入") -> dict:
    lines = [l.strip() for l in (text or "").splitlines() if l.strip()]
    added = 0
    for line in lines[:200]:
        if "：" in line or ":" in line:
            title, content = line.split("：", 1) if "：" in line else line.split(":", 1)
        else:
            title, content = line[:20], line
        add(title, content, category)
        added += 1
    return {"added": added}
