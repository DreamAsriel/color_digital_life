"""系统配置、访问控制、配置档案与主题。"""
from __future__ import annotations

import time

from global_base.auth import access_control
from global_base.config import config
from global_base.database.base_db import db
from global_base.observability import audit

from .privacy_guard import mask, strip_masked

SAFE_KEYS = ("llm", "memory", "learning", "output", "tts", "env", "identity",
             "backup", "monitor", "life", "web", "privacy", "plugins",
             "expression", "acl", "security")

THEMES = [
    {"id": "deep-space", "name": "深空", "desc": "默认的藏青星空"},
    {"id": "dawn", "name": "晨光", "desc": "暖白与浅金，适合白天"},
    {"id": "forest", "name": "苔原", "desc": "低饱和墨绿，安静"},
    {"id": "astr-dark", "name": "深色", "desc": "纯黑背景 · 浅色文字"},
    {"id": "astr-light", "name": "浅色", "desc": "纯白背景 · 深色文字"},
]


def current(masked: bool = True) -> dict:
    data = config.data
    subset = {k: data.get(k) for k in SAFE_KEYS if k in data}
    subset["project"] = data.get("project")
    subset["theme"] = config.get("web.theme", "deep-space")
    subset["themes"] = THEMES
    return mask(subset) if masked else subset


def update(patch: dict) -> dict:
    patch = strip_masked(patch or {})
    allowed = {k: v for k, v in patch.items() if k in SAFE_KEYS or k == "project"}
    if allowed:
        config.update(allowed)
    return {"ok": True, "config": current()}


# ----------------------------- 访问控制 -----------------------------
def acl_state() -> dict:
    return {
        "rules": access_control.rules(),
        "sources": access_control.session_sources(),
        "logs": access_control.blocked_logs(60),
        "admin_check": {u: access_control.is_admin(u) for u in (access_control.rules().get("admins") or [])},
    }


def acl_action(payload: dict) -> dict:
    action = payload.get("action", "update")
    if action == "update":
        access_control.update(payload.get("patch") or {})
    elif action == "add":
        access_control.add(payload.get("kind", "black"), payload.get("platform", "qq"),
                           payload.get("user_id", ""), payload.get("nickname", ""))
    elif action == "remove":
        access_control.remove(payload.get("kind", "black"), payload.get("user_id", ""))
    elif action == "clear_logs":
        db.col("acl_logs").replace_all([])
    else:
        return {"ok": False, "error": "未知操作"}
    audit.record("访问控制变更", f"{action} {payload.get('kind', '')} {payload.get('user_id', '')}")
    return {"ok": True, **acl_state()}


# ----------------------------- 配置档案 -----------------------------
def _profiles() -> dict:
    saved = db.get_kv("config_profiles") or {}
    items = saved.get("items") or []
    return {"active": saved.get("active", "default"), "items": items}


def profiles_action(payload: dict) -> dict:
    action = payload.get("action", "list")
    saved = db.get_kv("config_profiles") or {"active": "default", "items": []}
    items = list(saved.get("items") or [])
    name = (payload.get("name") or "").strip() or "default"
    if action == "save":
        data = {k: config.data.get(k) for k in SAFE_KEYS if k in config.data}
        items = [i for i in items if i.get("name") != name]
        items.append({"name": name, "at": time.time(), "keys": sorted(data.keys()),
                      "size": len(str(data))})
        if len(items) > 20:
            items = items[-20:]
        saved = {"active": name, "items": items, "data": {**((saved.get("data") or {})), name: data}}
        db.set_kv("config_profiles", saved)
        audit.record("保存配置档案", name)
    elif action == "load":
        data = ((saved.get("data") or {}).get(name)) or {}
        if not data:
            return {"ok": False, "error": "档案不存在"}
        config.update(data)
        saved["active"] = name
        db.set_kv("config_profiles", saved)
        audit.record("载入配置档案", name)
    elif action == "delete":
        items = [i for i in items if i.get("name") != name]
        data = saved.get("data") or {}
        data.pop(name, None)
        saved = {"active": saved.get("active", "default"), "items": items, "data": data}
        db.set_kv("config_profiles", saved)
        audit.record("删除配置档案", name)
    elif action != "list":
        return {"ok": False, "error": "未知操作"}
    return {"ok": True, "profiles": _profiles(), "config": current()}


def register(api):
    api.add("GET", "/api/config", lambda body, query: {"ok": True, "config": current()})
    api.add("POST", "/api/config", lambda body, query: update(body.get("patch") or body))
    api.add("GET", "/api/acl", lambda body, query: {"ok": True, **acl_state()})
    api.add("POST", "/api/acl", lambda body, query: acl_action(body))
    api.add("GET", "/api/config/profiles", lambda body, query: {"ok": True, "profiles": _profiles(),
                                                               "config": current()})
    api.add("POST", "/api/config/profiles", lambda body, query: profiles_action(body))
