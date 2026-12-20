"""访问控制：黑名单 / 白名单 / 管理员（QQ 号）与拦截日志。

规则优先级（与 AstrBot 访问控制一致）：
1. 黑名单优先：命中即拦截，管理员也不豁免（可配置管理员豁免关闭）。
2. 白名单开启时：只响应白名单内会话。
3. 管理员：管理员 QQ 默认豁免白名单/黑名单（可分别配置群聊、私聊）。
"""
from __future__ import annotations

import time

from global_base.config import config
from global_base.database.base_db import db


def rules() -> dict:
    return config.get("acl", {}) or {}


def _norm(items) -> list[str]:
    if isinstance(items, str):
        items = [x.strip() for x in items.replace("，", ",").split(",")]
    return [str(x).strip() for x in (items or []) if str(x).strip()]


def is_admin(user_id: str) -> bool:
    return str(user_id) in _norm(rules().get("admins"))


def check(platform: str, user_id: str, nickname: str = "", is_group: bool = False) -> dict:
    r = rules()
    uid = str(user_id or "")
    admin = is_admin(uid)
    if not r.get("enabled", True):
        return {"allow": True, "reason": "访问控制未启用", "admin": admin}
    black = _norm(r.get("blacklist"))
    white = _norm(r.get("whitelist"))
    if uid in black:
        bypass = (r.get("admin_group_ignore") and is_group) or (r.get("admin_private_ignore") and not is_group)
        if admin and bypass:
            return {"allow": True, "reason": "管理员豁免", "admin": True}
        _log_blocked(platform, uid, nickname, "黑名单")
        return {"allow": False, "reason": "黑名单", "admin": admin}
    if r.get("whitelist_enabled"):
        if uid not in white:
            if admin and r.get("admin_bypass", True):
                return {"allow": True, "reason": "管理员豁免白名单", "admin": True}
            _log_blocked(platform, uid, nickname, "不在白名单")
            return {"allow": False, "reason": "不在白名单", "admin": admin}
    return {"allow": True, "reason": "放行", "admin": admin}


def _log_blocked(platform: str, user_id: str, nickname: str, reason: str) -> None:
    if not rules().get("log_blocked", True):
        return
    db.col("acl_logs").insert({
        "platform": platform, "user_id": user_id, "nickname": nickname,
        "reason": reason, "at": time.time(),
    })
    rows = db.col("acl_logs").all()
    if len(rows) > 1000:
        db.col("acl_logs").replace_all(rows[-800:])


def blocked_logs(limit: int = 50) -> list[dict]:
    return db.col("acl_logs").all()[-limit:][::-1]


def update(patch: dict) -> dict:
    current = rules()
    for key in ("enabled", "whitelist_enabled", "admin_bypass", "log_blocked",
                "admin_group_ignore", "admin_private_ignore"):
        if key in patch and patch[key] is not None:
            current[key] = bool(patch[key])
    for key in ("whitelist", "blacklist", "admins"):
        if key in patch:
            current[key] = _norm(patch[key])
    config.set("acl", current)
    return current


def add(kind: str, platform: str, user_id: str, nickname: str = "") -> dict:
    kind = "admins" if kind in ("admin", "admins") else ("whitelist" if kind in ("white", "whitelist") else "blacklist")
    current = rules()
    items = _norm(current.get(kind))
    uid = str(user_id).strip()
    if uid and uid not in items:
        items.append(uid)
    current[kind] = items
    config.set("acl", current)
    return current


def remove(kind: str, user_id: str) -> dict:
    key = "admins" if kind in ("admin", "admins") else ("whitelist" if kind in ("white", "whitelist") else "blacklist")
    current = rules()
    current[key] = [x for x in _norm(current.get(key)) if x != str(user_id)]
    config.set("acl", current)
    return current


def session_sources(limit: int = 80) -> list[dict]:
    """供“选择会话来源”下拉：来自平台消息、关系表与身份表。"""
    out: dict[str, dict] = {}
    for row in db.col("platform_messages").all()[-200:]:
        uid = str(row.get("user_id", ""))
        if not uid:
            continue
        key = f"{row.get('platform', 'qq')}:{uid}"
        out[key] = {"platform": row.get("platform", "qq"), "user_id": uid,
                    "nickname": row.get("nickname", ""), "last": row.get("at", 0)}
    for rel in db.col("relations").all():
        uid = str(rel.get("user", ""))
        if uid:
            out.setdefault(f"qq:{uid}", {"platform": rel.get("platform", "qq"), "user_id": uid,
                                         "nickname": "关系：" + uid, "last": 0})
    for ident in db.col("identities").all():
        for acc in ident.get("accounts", []):
            uid = str(acc.get("account", ""))
            if uid:
                out.setdefault(f"{acc.get('platform', 'qq')}:{uid}",
                               {"platform": acc.get("platform", "qq"), "user_id": uid,
                                "nickname": ident.get("name", ""), "last": 0})
    items = sorted(out.values(), key=lambda x: x.get("last", 0), reverse=True)
    return items[:limit]
