"""向量编码、粗筛、重排序召回。"""
from __future__ import annotations

import time

from global_base.config import config
from global_base.database.base_db import db
from global_base.utils import llm_client

from . import memory_classify


def ensure_vector(item: dict) -> list[float]:
    vec = item.get("vector")
    if isinstance(vec, list) and len(vec) >= 32:
        return vec
    vec = llm_client.local_embed(item.get("text", ""))
    db.col("memories").update(item["id"], {"vector": vec})
    return vec


def recall(query: str, user_id: str = "owner", limit: int | None = None,
           max_isolation: str = "private") -> list[dict]:
    limit = int(limit or config.get("memory.recall_limit", 8))
    qv = llm_client.local_embed(query)
    allowed = memory_classify.ISOLATION.get(max_isolation, 2)
    now = time.time()
    scored = []
    for m in db.col("memories").all():
        if m.get("user_id") not in (user_id, "owner") and m.get("isolation") in ("private", "secret"):
            continue
        if memory_classify.ISOLATION.get(m.get("isolation", "private"), 2) > allowed:
            continue
        vec = m.get("vector")
        if not isinstance(vec, list):
            vec = ensure_vector(m)
        sim = llm_client.cosine(qv, vec)
        weight = memory_classify.decay_weight(m, now)
        score = sim * 0.68 + weight * 0.32
        scored.append((score, sim, m))
    scored.sort(key=lambda x: x[0], reverse=True)
    top = scored[: max(limit * 2, 12)]
    if not top:
        return []
    docs = [m.get("text", "") for _s, _sim, m in top]
    try:
        rerank_scores = llm_client.rerank(query, docs)
    except Exception:
        rerank_scores = [0.0] * len(docs)
    merged = []
    for i, (score, sim, m) in enumerate(top):
        rr = rerank_scores[i] if i < len(rerank_scores) else 0.0
        final = score * 0.55 + sim * 0.25 + max(0.0, rr) * 0.20
        merged.append({"score": round(final, 4), "similarity": round(sim, 4), "memory": m})
    merged.sort(key=lambda x: x["score"], reverse=True)
    result = merged[:limit]
    for r in result:
        m = r["memory"]
        db.col("memories").update(m["id"], {
            "last_recalled": now,
            "recall_count": int(m.get("recall_count", 0)) + 1,
        })
    return result


def add(text: str, user_id: str = "owner", kind: str = "", importance: float | None = None,
        valence: float | None = None, tags: list[str] | None = None, isolation: str | None = None) -> dict:
    cat, priority = memory_classify.classify(text, kind)
    weight = importance if importance is not None else memory_classify.PRIORITIES.get(priority, 0.45)
    item = {
        "text": text.strip(),
        "category": cat,
        "priority": priority,
        "weight": round(float(weight), 3),
        "valence": round(float(valence if valence is not None else 0.0), 3),
        "tags": tags or [],
        "user_id": user_id,
        "isolation": isolation or memory_classify.isolation_level(text),
        "vector": llm_client.local_embed(text),
        "recall_count": 0,
        "source": "chat",
    }
    saved = db.col("memories").insert(item, prefix="mem_")
    try:
        from global_base.lifecycle_hooks import hooks
        hooks.emit("on_memory_created", {"memory": saved, "text": saved.get("text", ""),
                                         "user_id": user_id, "kind": cat})
    except Exception:
        pass
    return saved
