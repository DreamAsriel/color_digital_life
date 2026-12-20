"""短视频平台生态对接（抖音 / B站）：刷视频、评论、投稿的调度占位实现。"""
from __future__ import annotations

import time

from global_base.config import config
from global_base.database.base_db import db
from global_base.observability.logger_core import log


def cfg(platform: str) -> dict:
    return config.get(f"platforms.{platform}", {}) or {}


def test(platform: str) -> dict:
    c = cfg(platform)
    if not c.get("api_url"):
        return {"ok": False, "msg": "未配置开放接口地址"}
    return {"ok": True, "msg": "接口地址已填写（具体协议需按平台开放平台对接）"}


def browse_plan(platform: str) -> dict:
    c = cfg(platform)
    now = time.localtime()
    if not c.get("enabled"):
        return {"enabled": False, "reason": "未启用"}
    limit = int(c.get("daily_limit", 20))
    today = time.strftime("%Y-%m-%d")
    used = db.get_kv(f"browse_{platform}_{today}") or 0
    allowed = now.tm_hour in (12, 13, 19, 20, 21, 22) and used < limit
    return {"enabled": True, "allowed_now": allowed, "used": used, "limit": limit,
            "next_window": "12:00-13:59 / 19:00-22:59"}


def record_browse(platform: str, count: int = 1) -> dict:
    today = time.strftime("%Y-%m-%d")
    key = f"browse_{platform}_{today}"
    used = int(db.get_kv(key) or 0) + count
    db.set_kv(key, used)
    db.col("platform_actions").insert({"platform": platform, "action": "browse", "count": count, "at": time.time()})
    return {"used": used}


def reply_comment(platform: str, content: str, target: str = "") -> dict:
    log.info("拟回复评论", {"platform": platform, "target": target, "content": content[:60]})
    db.col("platform_actions").insert({"platform": platform, "action": "comment", "target": target,
                                       "content": content, "at": time.time()})
    return {"ok": True, "queued": True}
