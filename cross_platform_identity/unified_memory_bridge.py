"""跨账号、跨平台、群聊私聊记忆统一合并。"""
from __future__ import annotations

from global_base.database.base_db import db

from . import cross_id_judge


def identity_user_id(platform: str, account: str, nickname: str = "", text: str = "") -> str:
    ident = cross_id_judge.resolve(platform, account, nickname, text)
    return ident["id"]


def merge_memories(identity_id: str, account_ids: list[str]) -> int:
    """把多个平台账号的记忆统一挂到身份 ID 下。"""
    merged = 0
    for m in db.col("memories").all():
        if m.get("user_id") in account_ids and m.get("user_id") != identity_id:
            db.col("memories").update(m["id"], {"user_id": identity_id})
            merged += 1
    if merged:
        from global_base.observability.logger_core import log
        log.info("记忆合并到统一身份", {"identity": identity_id, "count": merged})
    return merged


def unified_index(identity_id: str) -> dict:
    items = [m for m in db.col("memories").all() if m.get("user_id") in (identity_id, "owner")]
    channels = {}
    for c in db.col("conversations").all():
        if c.get("user_id") == identity_id or identity_id == "owner":
            channels[c.get("channel", "private")] = channels.get(c.get("channel", "private"), 0) + 1
    return {"identity": identity_id, "memories": len(items), "channels": channels,
            "recent": [m.get("text", "")[:40] for m in items[-5:]]}


def bind_account(platform: str, account: str, nickname: str = "") -> dict:
    ident = cross_id_judge.resolve(platform, account, nickname)
    db.col("identities").update(ident["id"], {"unified": True})
    return ident
