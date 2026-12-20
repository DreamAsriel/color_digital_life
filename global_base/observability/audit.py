"""安全审计：记录敏感操作，供设置页查看。"""
from __future__ import annotations

import time

from global_base.database.base_db import db
from global_base.observability.logger_core import log


def record(action: str, detail: str = "", actor: str = "admin", level: str = "info") -> dict:
    row = {"action": action, "detail": detail[:300], "actor": actor, "level": level, "at": time.time()}
    try:
        item = db.col("audit_logs").insert(row)
        rows = db.col("audit_logs").all()
        if len(rows) > 800:
            db.col("audit_logs").replace_all(rows[-600:])
        log.info("审计", {"action": action, "detail": detail[:120]})
        return item
    except Exception as exc:
        log.warning("审计写入失败", {"err": repr(exc)[:100]})
        return row


def list_logs(limit: int = 80) -> list[dict]:
    return db.col("audit_logs").all()[-limit:][::-1]
