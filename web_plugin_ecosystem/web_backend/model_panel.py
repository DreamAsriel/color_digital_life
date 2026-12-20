"""模型管理页：六类模型配置、连通性测试。"""
from __future__ import annotations

import time
import uuid

from global_base.config import config
from global_base.utils import llm_client

from .privacy_guard import mask, strip_masked

KINDS = ["chat", "voice", "image", "semantic", "embedding", "rerank"]
KIND_ALIASES = {"embed": "embedding", "embedding": "embedding", "tts": "voice",
                "language": "semantic"}


def groups(masked: bool = True) -> dict:
    out = {}
    for kind in KINDS:
        items = config.get(f"models.{kind}", []) or []
        out[kind] = mask(items) if masked else items
    return out


def _clean(model: dict) -> dict:
    m = dict(model or {})
    m.setdefault("id", f"{m.get('kind', 'chat')}_{uuid.uuid4().hex[:8]}")
    m.setdefault("name", "未命名模型")
    m.setdefault("base_url", "")
    m.setdefault("model", "")
    m.setdefault("temperature", 0.8)
    m.setdefault("max_tokens", 900)
    m.setdefault("enabled", True)
    return strip_masked(m)


def upsert(kind: str, model: dict) -> dict:
    model = _clean(model)
    model["kind"] = kind
    if kind == "voice":
        model.setdefault("voice", "alloy")
    items = list(config.get(f"models.{kind}", []) or [])
    old = None
    for i, it in enumerate(items):
        if it.get("id") == model.get("id"):
            old = it
            items[i] = {**it, **model}
            break
    if old is None:
        if not model.get("id"):
            model["id"] = f"{kind}_{uuid.uuid4().hex[:8]}"
        items.append(model)
    else:
        # 掩码提交时保留原密钥
        if model.get("api_key") in (None, "", "••••••") and old.get("api_key"):
            for i, it in enumerate(items):
                if it.get("id") == old.get("id"):
                    items[i]["api_key"] = old["api_key"]
    config.set(f"models.{kind}", items)
    return {"ok": True, "groups": groups()}


def delete(kind: str, model_id: str) -> dict:
    items = [m for m in (config.get(f"models.{kind}", []) or []) if m.get("id") != model_id]
    config.set(f"models.{kind}", items)
    return {"ok": True, "groups": groups()}


def test(kind: str, model: dict) -> dict:
    raw = config.get(f"models.{kind}", []) or []
    saved = None
    for m in raw:
        if m.get("id") == (model or {}).get("id"):
            saved = dict(m)
            break
    target = dict(saved or {})
    for k, v in (model or {}).items():
        if v is not None:
            target[k] = v
    # 掩码时用已保存的密钥
    if target.get("api_key") in ("", "••••••", None) and saved:
        target["api_key"] = saved.get("api_key", "")
    target["kind"] = kind
    if kind == "voice":
        target.setdefault("voice", "alloy")
    return llm_client.test_connection(target)


def register(api):
    def get_models(body, query):
        return {"ok": True, "groups": groups(), "kinds": KINDS}

    def post_models(body, query):
        action = body.get("action")
        kind = body.get("kind", "chat")
        kind = KIND_ALIASES.get(kind, kind)
        payload_model = dict(body.get("model") or {})
        if body.get("id") and not payload_model.get("id"):
            payload_model["id"] = body.get("id")
        if action == "add":
            return upsert(kind, payload_model)
        if action == "update":
            return upsert(kind, payload_model)
        if action == "delete":
            return delete(kind, body.get("id", ""))
        if action == "test":
            result = test(kind, payload_model)
            return {"ok": True, "test": result, "groups": groups()}
        return {"ok": False, "error": "未知操作"}

    api.add("GET", "/api/models", get_models)
    api.add("POST", "/api/models", post_models)
