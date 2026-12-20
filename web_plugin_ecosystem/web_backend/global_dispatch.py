"""Web 全局路由、接口调度、鉴权。"""
from __future__ import annotations

import json
import time
import traceback
import urllib.parse

from global_base.auth import auth_core
from global_base.config import config
from global_base.database.base_db import db
from global_base.observability.logger_core import log

PUBLIC = {("POST", "/api/login"), ("GET", "/api/session"), ("GET", "/api/health"),
          ("POST", "/api/onebot/event")}


class Api:
    def __init__(self):
        self.routes: dict[tuple[str, str], callable] = {}
        self.registered: list[str] = []

    def add(self, method: str, path: str, fn) -> None:
        self.routes[(method.upper(), path)] = fn
        self.registered.append(f"{method.upper()} {path}")

    def find(self, method: str, path: str):
        return self.routes.get((method.upper(), path))

    def dispatch(self, method: str, path: str, query: dict, body: dict, headers: dict) -> tuple[int, object, str]:
        method = method.upper()
        fn = self.find(method, path)
        if fn is None:
            return 404, {"ok": False, "error": f"not found: {path}"}, "json"
        token = headers.get("x-token") or query.get("token", "")
        # 让 /api/session 等读取 query.token 的处理器也能拿到 X-Token 头里的令牌
        if token and not query.get("token"):
            query["token"] = token
        if (method, path) not in PUBLIC and not auth_core.check(token or ""):
            return 401, {"ok": False, "error": "unauthorized"}, "json"
        if (method, path) not in PUBLIC and auth_core.must_change(token or ""):
            allowed = (path == "/api/logout" or
                       (path == "/api/settings" and method == "POST"
                        and str(body.get("action", "")) == "password"))
            if not allowed:
                return 403, {"ok": False, "error": "首次登录须先修改初始密码",
                             "code": "PASSWORD_CHANGE_REQUIRED",
                             "must_change_password": True}, "json"
            body["_auth_token"] = token
        started = time.time()
        try:
            result = fn(body, query)
        except Exception as exc:
            log.exception("接口异常", {"path": path, "err": repr(exc)[:200]})
            return 500, {"ok": False, "error": str(exc)[:300]}, "json"
        cost = time.time() - started
        if cost > 1.0:
            log.warning("接口较慢", {"path": path, "cost": round(cost, 2)})
        if isinstance(result, tuple):
            if len(result) == 3:
                return result[0], result[1], result[2]
            return 200, result[0], result[1]
        return 200, result, "json"


api = Api()


def _register_panels() -> None:
    from . import (character_panel, config_panel, context_panel, creation_panel, dashboard,
                   decision_think_panel, environment_panel, external_panel, learning_panel,
                   log_view, memory_panel, model_panel, output_panel, platform_panel,
                   plugin_panel, settings_panel, state_panel)
    for module in (dashboard, state_panel, model_panel, config_panel, log_view, character_panel,
                   learning_panel, memory_panel, environment_panel, decision_think_panel,
                   creation_panel, output_panel, external_panel, settings_panel, platform_panel,
                   plugin_panel, context_panel):
        module.register(api)


def register_core_routes() -> None:
    def login(body, query):
        return auth_core.login(body.get("password", ""))

    def logout(body, query):
        token = body.get("token") or ""
        auth_core.logout(token)
        return {"ok": True}

    def session(body, query):
        token = query.get("token") or ""
        logged = auth_core.check(token)
        return {"ok": True, "logged_in": logged, "username": config.get("auth.username", "admin"),
                "version": config.get("project.version", "1.0.0"), "need_setup": auth_core.need_setup(),
                "must_change_password": bool(logged and auth_core.must_change(token)),
                "initial_password_file": str(auth_core.INITIAL_PASSWORD_FILE)
                if logged and auth_core.must_change(token) else ""}

    def chat(body, query):
        from core_basic_capability.decision_system import wording_decide
        from core_basic_capability import semantic_debounce
        from web_plugin_ecosystem.plugin_system.plugin_manager import manager
        raw_text = body.get("text", "")
        user_id = body.get("user_id", "owner")
        channel = body.get("channel", "private")
        try:
            decision = semantic_debounce.submit(
                raw_text, user_id=user_id, channel=channel,
                session_id=body.get("session_id", ""),
                is_admin=bool(body.get("is_admin", False)))
        except Exception as exc:
            decision = {"owner": True, "merged": False, "bypassed": True, "text": raw_text,
                        "messages": [raw_text], "batch_id": "", "reason": f"防抖异常：{exc}"}
        if decision.get("merged") and not decision.get("bypassed"):
            return {"ok": True, "ignored": False, "merged": True, "reply": "", "chunks": [],
                    "reason": decision.get("reason", "消息已合并到同一批"),
                    "debounce_batch_id": decision.get("batch_id", ""),
                    "debounce_messages": decision.get("messages", []),
                    "debounced": True}
        text = str(decision.get("text") or raw_text)
        result = wording_decide.respond(text, user_id, channel)
        result["debounced"] = bool(decision.get("batch_id")) and not decision.get("bypassed")
        result["debounce_batch_id"] = decision.get("batch_id", "")
        result["debounce_messages"] = decision.get("messages", [raw_text])
        result["debounce_reason"] = decision.get("reason", "")
        try:
            manager.on_message({"text": text, "emotion": result.get("emotion", {}).get("name")})
        except Exception:
            pass
        return result

    def history(body, query):
        rows = db.col("conversations").all()[-int(query.get("limit", 50)):]
        return {"ok": True, "messages": rows}

    def outbox(body, query):
        rows = [r for r in db.col("outbox").all() if not r.get("read")]
        return {"ok": True, "messages": rows[-20:]}

    def tts(body, query):
        from . import output_panel
        text = query.get("text", "")
        if not text:
            return 400, {"ok": False, "error": "缺少文本"}, "json"
        result = output_panel.synthesize(text)
        if not result.get("ok"):
            return 404, {"ok": False, "error": result.get("error", "tts 不可用")}, "json"
        try:
            with open(result["path"], "rb") as f:
                data = f.read()
            return 200, data, "audio/wav"
        except OSError:
            return 404, {"ok": False, "error": "音频文件缺失"}, "json"

    def avatar(body, query):
        from .avatar_render import avatar_svg
        return 200, avatar_svg().encode("utf-8"), "image/svg+xml"

    api.add("POST", "/api/login", login)
    api.add("POST", "/api/logout", logout)
    api.add("GET", "/api/session", session)
    api.add("POST", "/api/chat", chat)
    api.add("GET", "/api/chat/history", history)
    api.add("GET", "/api/chat/outbox", outbox)
    api.add("GET", "/api/tts", tts)
    api.add("GET", "/api/avatar.svg", avatar)


_initialized = False


def init() -> Api:
    global _initialized
    if _initialized:
        return api
    _initialized = True
    _register_panels()
    register_core_routes()
    log.info("接口注册完成", {"count": len(api.registered)})
    return api


def handle(method: str, raw_path: str, body_bytes: bytes, headers: dict) -> tuple[int, object, str]:
    init()
    parsed = urllib.parse.urlparse(raw_path)
    path = parsed.path.rstrip("/") or "/"
    query = {k: v[-1] for k, v in urllib.parse.parse_qs(parsed.query).items()}
    body = {}
    if body_bytes:
        try:
            body = json.loads(body_bytes.decode("utf-8"))
        except Exception:
            body = {}
    if not isinstance(body, dict):
        body = {}
    try:
        return api.dispatch(method, path, query, body, headers)
    except Exception as exc:
        log.exception("调度失败", {"path": path})
        return 500, {"ok": False, "error": str(exc)[:200]}, "json"
