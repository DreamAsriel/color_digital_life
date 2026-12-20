"""跨平台身份判定、用户唯一锚定。"""
from __future__ import annotations

import difflib
import time

from global_base.config import config
from global_base.database.base_db import db
from global_base.observability.logger_core import log


def identities() -> list[dict]:
    return db.col("identities").all()


def _score(existing: dict, platform: str, account: str, nickname: str, text: str) -> float:
    score = 0.0
    for acc in existing.get("accounts", []):
        if acc.get("platform") == platform and acc.get("account") == account:
            return 1.0
        if nickname and acc.get("nickname"):
            score = max(score, difflib.SequenceMatcher(None, nickname, acc["nickname"]).ratio() * 0.55)
    markers = existing.get("markers", [])
    if markers:
        hit = sum(1 for m in markers if m and m in text)
        score += min(0.35, hit * 0.12)
    return score


def resolve(platform: str, account: str, nickname: str = "", text: str = "") -> dict:
    """把某个平台账号解析到唯一身份；必要时新建。"""
    threshold = float(config.get("identity.threshold", 0.62))
    for ident in identities():
        for acc in ident.get("accounts", []):
            if acc.get("platform") == platform and acc.get("account") == account:
                return ident
    best, best_score = None, 0.0
    # 关闭跨身份识别时仅按「平台+账号」精确匹配；不再根据昵称或文本标记自动关联新账号。
    enabled = bool(config.get("identity.enabled", True))
    if enabled and config.get("identity.auto_merge", True):
        for ident in identities():
            s = _score(ident, platform, account, nickname, text)
            if s > best_score:
                best, best_score = ident, s
    now = time.time()
    if best and best_score >= threshold:
        best.setdefault("accounts", []).append({"platform": platform, "account": account,
                                                "nickname": nickname, "linked_at": now, "score": round(best_score, 3)})
        db.col("identities").update(best["id"], {"accounts": best["accounts"], "updated_at": now})
        log.info("跨身份合并", {"identity": best.get("name"), "platform": platform, "score": round(best_score, 2)})
        return best
    ident = db.col("identities").insert({
        "name": nickname or f"{platform}:{account}",
        "accounts": [{"platform": platform, "account": account, "nickname": nickname, "linked_at": now}],
        "markers": [], "relation": 0.4, "created_at": now,
    }, prefix="uid_")
    log.info("新建身份", {"name": ident["name"]})
    return ident


def link(identity_id: str, platform: str, account: str, nickname: str = "") -> dict | None:
    ident = db.col("identities").get(identity_id)
    if not ident:
        return None
    accounts = ident.setdefault("accounts", [])
    if not any(a["platform"] == platform and a["account"] == account for a in accounts):
        accounts.append({"platform": platform, "account": account, "nickname": nickname, "linked_at": time.time()})
    return db.col("identities").update(identity_id, {"accounts": accounts, "updated_at": time.time()})


def unlink(identity_id: str, platform: str, account: str) -> dict | None:
    ident = db.col("identities").get(identity_id)
    if not ident:
        return None
    accounts = [a for a in ident.get("accounts", []) if not (a["platform"] == platform and a["account"] == account)]
    return db.col("identities").update(identity_id, {"accounts": accounts, "updated_at": time.time()})


def candidates(text: str) -> list[dict]:
    """按行为特征给出可能的同一人候选。"""
    out = []
    for ident in identities():
        markers = ident.get("markers", [])
        hit = [m for m in markers if m and m in text]
        if hit:
            out.append({"identity": ident, "hits": hit})
    return out
