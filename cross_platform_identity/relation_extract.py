"""从聊天记录里自动归纳关系：私聊 / 群聊分开统计与策略。"""
from __future__ import annotations

import math
import time

from global_base.config import config
from global_base.database.base_db import db
from global_base.observability.logger_core import log

POS = ["喜欢", "谢谢", "开心", "哈哈", "晚安", "早安", "辛苦", "想你", "厉害", "可爱", "陪"]
NEG = ["烦", "滚", "讨厌", "闭嘴", "生气", "难过", "哭", "失望", "无语", "累"]


def _strategy(session: str) -> dict:
    cfg = config.get("relations", {}) or {}
    return cfg.get(session) or cfg.get("private") or {}


def _sentiment(text: str) -> float:
    t = text or ""
    pos = sum(1 for w in POS if w in t)
    neg = sum(1 for w in NEG if w in t)
    if pos + neg == 0:
        return 0.0
    return (pos - neg) / (pos + neg)


def collect() -> dict:
    """按会话聚合消息：web 私聊 / onebot 私聊 / onebot 群聊。"""
    buckets: dict[tuple[str, str, str], dict] = {}

    def add(platform: str, session: str, key: str, nickname: str, text: str, at: float, role: str):
        k = (platform, session, str(key))
        b = buckets.setdefault(k, {"platform": platform, "session": session, "key": str(key),
                                   "nickname": nickname or str(key), "count": 0, "pos": 0.0,
                                   "neg": 0.0, "last_at": 0.0, "samples": []})
        b["count"] += 1
        s = _sentiment(text)
        if s > 0:
            b["pos"] += s
        elif s < 0:
            b["neg"] += -s
        b["last_at"] = max(b["last_at"], at or 0)
        if len(b["samples"]) < 3:
            b["samples"].append((text or "")[:24])
        if nickname:
            b["nickname"] = nickname

    for row in db.col("conversations").all():
        if row.get("role") != "user":
            continue
        ch = row.get("channel", "private")
        if ch == "group":
            continue
        add("web", "private", "owner", "主人", row.get("text", ""), float(row.get("at", 0)), "user")

    for row in db.col("platform_messages").all():
        if row.get("blocked"):
            continue
        group_id = str(row.get("group_id") or "")
        session = "group" if group_id else "private"
        key = group_id if group_id else str(row.get("user_id") or "")
        add(row.get("platform", "onebot"), session, key, row.get("nickname", ""),
            row.get("text", ""), float(row.get("at", 0)), "user")
    return buckets


def _level(count: int, pos: float, neg: float) -> float:
    base = 0.3 + min(0.5, math.log1p(count) / 9.0)
    ratio = (pos - neg) / max(1.0, pos + neg)
    return round(max(0.1, min(0.95, base + ratio * 0.12)), 3)


def extract(force: bool = False) -> dict:
    buckets = collect()
    created = updated = 0
    for (_p, _s, _k), b in buckets.items():
        session = b["session"]
        strategy = _strategy(session)
        level = _level(int(b["count"]), b["pos"], b["neg"])
        if session == "group":
            tone = "克制、看气氛" if level < 0.6 else "放松、会接梗"
            note = f"群聊：共 {b['count']} 条，最近 {(time.strftime('%m-%d %H:%M', time.localtime(b['last_at'])) if b['last_at'] else '未知')}"
        else:
            tone = "亲近自然" if level >= 0.6 else ("礼貌但有距离" if level < 0.45 else "温和、有分寸")
            note = f"私聊：共 {b['count']} 条，最近 {(time.strftime('%m-%d %H:%M', time.localtime(b['last_at'])) if b['last_at'] else '未知')}"
        existing = None
        for rel in db.col("relations").all():
            if rel.get("platform") == b["platform"] and rel.get("session") == session and \
                    str(rel.get("session_key") or rel.get("user") or "") == b["key"]:
                existing = rel
                break
        payload = {
            "platform": b["platform"], "session": session, "session_key": b["key"],
            "user": b["nickname"] or b["key"], "nickname": b["nickname"],
            "level": level, "message_count": b["count"], "tone": tone,
            "strategy_reply_probability": strategy.get("reply_probability"),
            "strategy_proactive": strategy.get("proactive"),
            "note": note, "auto": True, "updated_at": time.time(),
        }
        if existing:
            if existing.get("auto") or force:
                db.col("relations").update(existing["id"], payload)
                updated += 1
        else:
            db.col("relations").insert(payload, prefix="rel_")
            created += 1
    log.info("关系自动归纳", {"sessions": len(buckets), "created": created, "updated": updated})
    return {"scanned": len(buckets), "created": created, "updated": updated}


def summary(relations: list[dict]) -> dict:
    private = [r for r in relations if r.get("session") != "group"]
    group = [r for r in relations if r.get("session") == "group"]
    return {"private": len(private), "group": len(group),
            "private_avg": round(sum(float(r.get("level", 0)) for r in private) / len(private), 2) if private else 0,
            "group_avg": round(sum(float(r.get("level", 0)) for r in group) / len(group), 2) if group else 0}
