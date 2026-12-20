"""创作中心：绘画、文本创作。"""
from __future__ import annotations

from core_basic_capability import art_creation, interaction_complement


def state() -> dict:
    ready, why = interaction_complement.is_ready()
    return {
        "config": interaction_complement.config_state(),
        "artworks": interaction_complement.artworks(),
        "image_models": interaction_complement.image_models(),
        "ready": ready,
        "ready_reason": why,
        "proactive": art_creation.status(),
    }


def update(payload: dict) -> dict:
    action = payload.get("action")
    if action == "config":
        interaction_complement.save_config(payload.get("patch") or {})
    elif action == "generate":
        result = interaction_complement.generate(payload.get("prompt", ""), payload.get("style", ""))
        if isinstance(result, dict) and result.get("ok") is False:
            return {"ok": False, "error": result.get("error", "生成失败"), **state()}
    elif action == "proactive_run":
        result = art_creation.tick(force=True)
        if not result.get("ok"):
            return {"ok": False, "error": "；".join(result.get("blockers") or [result.get("error", "未触发")]),
                    **result, **state()}
        return {"ok": True, "run": result, **state()}
    elif action == "proactive_reset":
        art_creation.reset_state()
    elif action == "delete":
        interaction_complement.delete(payload.get("id", ""))
    elif action == "regenerate":
        art = None
        for a in interaction_complement.artworks():
            if a.get("id") == payload.get("id"):
                art = a
                break
        if art:
            interaction_complement.generate(art.get("prompt", ""), art.get("style", ""))
    else:
        return {"ok": False, "error": "未知操作"}
    return {"ok": True, **state()}


def register(api):
    api.add("GET", "/api/creation", lambda body, query: {"ok": True, **state()})
    api.add("POST", "/api/creation", lambda body, query: update(body))
