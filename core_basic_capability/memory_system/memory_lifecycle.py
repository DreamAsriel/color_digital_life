"""遗忘、巩固、冲突检测、归档封存。"""
from __future__ import annotations

import time

from global_base.database.base_db import db
from global_base.observability.logger_core import log
from global_base.utils import llm_client

from . import memory_classify


def sweep(archive_below: float | None = None) -> dict:
    """低于阈值的记忆归档；高频记忆巩固。"""
    threshold = float(archive_below if archive_below is not None else 0.06)
    now = time.time()
    archived, consolidated = 0, 0
    col = db.col("memories")
    for m in col.all():
        weight = memory_classify.decay_weight(m, now)
        if weight <= threshold and int(m.get("recall_count", 0)) == 0:
            db.col("memory_archive").insert({
                "text": m.get("text"), "category": m.get("category"),
                "at": now, "reason": "长期未唤醒，权重衰减至下限",
            })
            col.delete(m["id"])
            archived += 1
            continue
        patch = {"weight": weight, "priority": memory_classify.priority_label(weight)}
        if int(m.get("recall_count", 0)) >= 3:
            patch["weight"] = min(1.0, weight + 0.08)
            consolidated += 1
        col.update(m["id"], patch)
    if archived or consolidated:
        log.info("记忆维护完成", {"archived": archived, "consolidated": consolidated})
    return {"archived": archived, "consolidated": consolidated}


def consolidate(similarity: float = 0.93) -> dict:
    """合并高度相似的碎片记忆。"""
    col = db.col("memories")
    items = [m for m in col.all() if m.get("vector")]
    merged = 0
    removed = set()
    for i, a in enumerate(items):
        if a["id"] in removed:
            continue
        for b in items[i + 1:]:
            if b["id"] in removed or not b.get("vector"):
                continue
            if llm_client.cosine(a["vector"], b["vector"]) >= similarity:
                text = a.get("text", "")
                if b.get("text") and b["text"][:20] not in text:
                    text = text + "；" + b["text"]
                col.update(a["id"], {
                    "text": text[:600],
                    "weight": min(1.0, float(a.get("weight", 0.4)) + 0.12),
                    "recall_count": int(a.get("recall_count", 0)) + int(b.get("recall_count", 0)),
                })
                col.delete(b["id"])
                removed.add(b["id"])
                merged += 1
    return {"merged": merged}


def conflicts(min_similarity: float = 0.6) -> list[dict]:
    """相似但情感极性相反的冲突记忆。"""
    items = [m for m in db.col("memories").all() if m.get("vector")]
    found = []
    for i, a in enumerate(items):
        for b in items[i + 1:]:
            va, vb = float(a.get("valence", 0)), float(b.get("valence", 0))
            if va * vb >= 0:
                continue
            sim = llm_client.cosine(a["vector"], b["vector"])
            if sim >= min_similarity:
                found.append({"a": a["id"], "b": b["id"], "sim": round(sim, 3),
                              "a_text": a.get("text", "")[:36], "b_text": b.get("text", "")[:36]})
    return found[:20]


def archive_list(limit: int = 50) -> list[dict]:
    return db.col("memory_archive").all()[-limit:][::-1]


def purge_archive() -> int:
    col = db.col("memory_archive")
    items = col.all()
    col.replace_all([])
    return len(items)
