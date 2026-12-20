"""角色面板：人格卡片（一人格一资料卡）、人格切换、资料卡与关系配置。"""
from __future__ import annotations

import time

from global_base.config import config
from global_base.database.base_db import db
from global_base.utils import file_io

from core_basic_capability import language_postproc


def _persona_desc(pid: str, content: str) -> str:
    for line in content.splitlines():
        line = line.strip()
        if line and not line.startswith("#") and not line.startswith("-"):
            return line[:48]
    return "还没有填写人格描述"


def state() -> dict:
    personalities = []
    active = language_postproc.active_persona_id()
    for p in language_postproc.list_personas():
        pid = p["id"]
        content = language_postproc.load_persona(pid)
        c = language_postproc.card(pid)
        personalities.append({
            "id": pid,
            "name": p["name"] or c.get("name") or pid,
            "active": pid == active,
            "desc": _persona_desc(pid, content),
            "card": c,
            "content": content,
            "content_preview": content[:120],
        })
    return {
        "personas": personalities,
        "active": active,
        "content": language_postproc.load_persona(),
        "card": language_postproc.card(),
        "relations": relations(),
    }


def update(payload: dict) -> dict:
    action = payload.get("action", "save")
    pid = payload.get("id") or language_postproc.active_persona_id()
    if action == "select":
        config.set("personality.active", pid)
        return {"ok": True, **state()}
    if action == "save":
        if payload.get("content") is not None:
            language_postproc.save_persona(payload["content"], pid)
        if payload.get("card") is not None:
            language_postproc.save_card(payload["card"], pid)
        return {"ok": True, **state()}
    if action == "save_card":
        language_postproc.save_card(payload.get("card") or {}, pid)
        return {"ok": True, **state()}
    if action == "create":
        new_id = (payload.get("new_id") or "").strip() or f"persona_{int(time.time())}"
        new_id = new_id.replace(" ", "_").replace("/", "_").replace("\\", "_")
        name = (payload.get("name") or new_id).strip()
        content = payload.get("content") or f"# {name}\n\n## 身份\n你是 {name}。\n\n## 性格\n- 待填写\n"
        language_postproc.save_persona(content, new_id)
        language_postproc.save_card({"name": name, "style": "待填写", "tags": []}, new_id)
        known = config.get("personality.personas", []) or []
        if new_id not in known:
            known.append(new_id)
            config.set("personality.personas", known)
        return {"ok": True, **state()}
    if action == "delete":
        if pid in ("personality",):
            return {"ok": False, "error": "默认人格不能删除"}
        if pid == language_postproc.active_persona_id():
            return {"ok": False, "error": "不能删除当前使用中的人格"}
        path = file_io.ROOT / "data" / "personality" / f"{pid}.md"
        if path.exists():
            path.unlink()
        language_postproc.delete_card(pid)
        known = [p for p in (config.get("personality.personas", []) or []) if p != pid]
        config.set("personality.personas", known)
        return {"ok": True, **state()}
    return {"ok": False, "error": "未知操作"}


def relations() -> list[dict]:
    return db.col("relations").all()


def save_relation(payload: dict) -> dict:
    rel = payload.get("relation") or {}
    if rel.get("id"):
        db.col("relations").update(rel["id"], rel)
    else:
        db.col("relations").insert(rel, prefix="rel_")
    return {"ok": True, "relations": relations()}


def delete_relation(payload: dict) -> dict:
    db.col("relations").delete(payload.get("id", ""))
    return {"ok": True, "relations": relations()}


def _relations_action(body: dict) -> dict:
    action = body.get("action", "save")
    if action == "save":
        return save_relation(body)
    if action == "delete":
        return delete_relation(body)
    if action == "auto_extract":
        from cross_platform_identity import relation_extract
        result = relation_extract.extract(force=bool(body.get("force")))
        return {"ok": True, "result": result, "relations": relations(),
                "summary": relation_extract.summary(relations()),
                "strategy": config.get("relations", {})}
    if action == "strategy":
        rel = dict(config.get("relations", {}) or {})
        for session, patch in (body.get("patch") or {}).items():
            rel[session] = {**(rel.get(session) or {}), **(patch or {})}
        config.set("relations", rel)
        return {"ok": True, "relations": relations(), "strategy": rel}
    return {"ok": False, "error": "未知操作"}


def register(api):
    api.add("GET", "/api/character", lambda body, query: {"ok": True, **state()})
    api.add("POST", "/api/character", lambda body, query: update(body))
    api.add("GET", "/api/character/relations", lambda body, query: {
        "ok": True, "relations": relations(), "strategy": config.get("relations", {})})
    api.add("POST", "/api/character/relations", lambda body, query: _relations_action(body))
