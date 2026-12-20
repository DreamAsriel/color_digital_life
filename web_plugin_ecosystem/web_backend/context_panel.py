"""上下文注入 / 生命周期钩子状态：供「LLM 与系统」页审计每次聊天请求上报了什么。"""
from __future__ import annotations


def _status() -> dict:
    from core_basic_capability import context_injection
    from global_base.lifecycle_hooks import hooks
    status = context_injection.status()
    registry = hooks.status()
    status["hooks"] = registry.get("hooks", {})
    status["builtins_ready"] = registry.get("builtins_ready", False)
    status["hook_names"] = list(registry.get("hooks", {}).keys())
    try:
        from global_base.database.base_db import db
        import time as _time
        presence = db.get_kv("chat_presence") or {}
        status["chat_presence"] = dict(presence, active=float(presence.get("chat_active_until", 0) or 0) > _time.time())
    except Exception:
        status["chat_presence"] = {"active": False}
    return status


def register(api):
    api.add("GET", "/api/llm/context", lambda body, query: {"ok": True, **_status()})

    def preview(body, query):
        from core_basic_capability import context_injection
        meta = {k: v for k, v in (body or {}).items() if k in ("query", "user_id", "persona_id", "channel")}
        context = context_injection.build_context(meta)
        return {"ok": True, "context": context, "block": context_injection.render_context(context),
                "hooks": _status().get("hooks", {})}

    api.add("POST", "/api/llm/context", preview)
