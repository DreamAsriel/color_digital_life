"""实时日志、检索、过滤、查看。"""
from __future__ import annotations

from global_base.observability.logger_core import log


def register(api):
    def lines(body, query):
        return {"ok": True, "lines": log.lines(
            level=query.get("level", "ALL"),
            q=query.get("q", ""),
            limit=int(query.get("limit", 300)),
            offset=int(query.get("offset", 0)),
        )}

    def clear(body, query):
        log.clear()
        return {"ok": True}

    api.add("GET", "/api/logs", lines)
    api.add("POST", "/api/logs/clear", clear)
