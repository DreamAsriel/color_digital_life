"""记忆星图、关联索引、时序排序。"""
from __future__ import annotations

import math
import time

from global_base.database.base_db import db
from global_base.utils import llm_client

from . import memory_classify

CATEGORY_COLORS = {
    "chat": "#9fc4ff", "event": "#ffd479", "emotion": "#ff9ec7", "preference": "#b79bff",
    "knowledge": "#8fe3d0", "identity": "#ffe6a7", "relationship": "#ffb07a", "dream": "#c9b6ff",
}


def link_memories(threshold: float = 0.52) -> int:
    items = db.col("memories").all()
    linked = 0
    for i, a in enumerate(items):
        vec_a = a.get("vector") or []
        links = []
        for j, b in enumerate(items):
            if i == j or not b.get("vector"):
                continue
            sim = llm_client.cosine(vec_a, b.get("vector"))
            if sim >= threshold:
                links.append({"id": b["id"], "sim": round(sim, 3)})
        links.sort(key=lambda x: x["sim"], reverse=True)
        links = links[:6]
        if links:
            db.col("memories").update(a["id"], {"links": links})
            linked += 1
    return linked


def star_map(limit: int = 400) -> dict:
    items = db.col("memories").all()
    if not items:
        return {"points": [], "links": [], "stats": {"count": 0}}
    items = sorted(items, key=lambda m: m.get("created_at", 0))[-limit:]
    times = [float(m.get("created_at", 0)) for m in items]
    t_min, t_max = min(times), max(times)
    span = max(1.0, t_max - t_min)
    points, index = [], {}
    for i, m in enumerate(items):
        tnorm = (float(m.get("created_at", 0)) - t_min) / span
        valence = float(m.get("valence", 0.0))
        weight = memory_classify.decay_weight(m)
        angle = tnorm * math.pi * 2 * 1.6 + i * 0.05
        radius = 0.18 + tnorm * 0.78
        x = math.cos(angle) * radius
        y = math.sin(angle) * radius * 0.62 + valence * 0.22
        point = {
            "id": m["id"],
            "label": (m.get("text") or "")[:24],
            "x": round(x, 4), "y": round(y, 4),
            "weight": weight,
            "size": round(2.2 + weight * 7.5, 2),
            "valence": valence,
            "color": CATEGORY_COLORS.get(m.get("category", "chat"), "#9fc4ff"),
            "category": m.get("category", "chat"),
            "created_at": m.get("created_at"),
            "recall_count": m.get("recall_count", 0),
            "isolation": m.get("isolation", "private"),
        }
        points.append(point)
        index[m["id"]] = point
    links = []
    for m in items:
        for l in (m.get("links") or [])[:4]:
            if l["id"] in index and m["id"] in index:
                links.append({"a": m["id"], "b": l["id"], "sim": l["sim"]})
    if not links and len(points) > 1 and len(points) <= 160:
        link_memories(threshold=0.40)
        items = sorted(db.col("memories").all(), key=lambda m: m.get("created_at", 0))[-limit:]
        for m in items:
            for l in (m.get("links") or [])[:4]:
                if l["id"] in index and m["id"] in index:
                    links.append({"a": m["id"], "b": l["id"], "sim": l["sim"]})
    return {
        "points": points,
        "links": links,
        "stats": {
            "count": len(points),
            "core": sum(1 for p in points if p["weight"] >= 0.8),
            "avg_weight": round(sum(p["weight"] for p in points) / len(points), 3),
            "categories": {c: sum(1 for p in points if p["category"] == c) for c in CATEGORY_COLORS},
        },
    }


def timeline(limit: int = 80) -> list[dict]:
    items = sorted(db.col("memories").all(), key=lambda m: m.get("created_at", 0), reverse=True)[:limit]
    return [{
        "id": m["id"],
        "text": m.get("text", "")[:60],
        "category": m.get("category"),
        "weight": memory_classify.decay_weight(m),
        "at": m.get("created_at"),
        "valence": m.get("valence", 0),
    } for m in items]


def neighborhood(memory_id: str) -> dict:
    m = db.col("memories").get(memory_id)
    if not m:
        return {}
    nodes = []
    for l in (m.get("links") or []):
        other = db.col("memories").get(l["id"])
        if other:
            nodes.append({"id": other["id"], "text": other.get("text", "")[:40], "sim": l["sim"]})
    return {"memory": m, "neighbors": nodes}
