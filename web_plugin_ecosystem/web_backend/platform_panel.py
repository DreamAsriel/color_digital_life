"""第三方平台接入：登录（扫码）、配置、浏览调度、动作记录。

诚实标注：B 站为网页端公开接口（登录后真实可用）；抖音为未公开接口，需要 Cookie +
签名服务才可真实操作，否则走演示模式；微信需要自建 gewechat/wechatpadpro 网关。
"""
from __future__ import annotations

import time

from global_base.config import config
from global_base.database.base_db import db
from global_base.observability.logger_core import log
from global_base.utils import ffmpeg_tool

from cross_platform_identity.third_platform import (bilibili, browse_engine, douyin, onebot_client,
                                                    onebot_v11, qq_wechat)

from .privacy_guard import mask, strip_masked

PLATFORMS = {
    "onebot": "OneBot v11（QQ）",
    "wechat": "微信（第三方网关）",
    "douyin": "抖音",
    "bilibili": "哔哩哔哩",
}

ALIASES = {
    "addr": "ws_url", "api_url": "ws_url", "url": "ws_url", "webhook": "ws_url", "node": "ws_url",
    "access_token": "token", "app_secret": "token", "client_secret": "token",
    "secret": "webhook_secret",
}

MIRROR = {
    "onebot": {"api_url": "ws_url", "access_token": "token"},
    "wechat": {"webhook": "base_url"},
}

CUSTOM_PLATFORMS = ("douyin", "bilibili", "wechat")


def _deep_merge(base: dict, patch: dict) -> dict:
    out = dict(base or {})
    for k, v in (patch or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def _auth_all() -> dict:
    return db.get_kv("platform_auth") or {}


def _auth(platform: str) -> dict:
    return _auth_all().get(platform) or {}


def _set_auth(platform: str, data: dict | None) -> None:
    auth = _auth_all()
    if data:
        auth[platform] = data
    else:
        auth.pop(platform, None)
    db.set_kv("platform_auth", auth)


def logged_in(platform: str) -> bool:
    a = _auth(platform)
    if platform == "bilibili":
        return bool(a.get("cookie"))
    if platform == "douyin":
        return bool(a.get("cookie"))
    if platform == "wechat":
        return bool(a.get("wxid"))
    if platform == "onebot":
        return bool(onebot_client.status().get("connected"))
    return False


def capabilities(platform: str) -> dict:
    if platform == "bilibili":
        has = logged_in("bilibili")
        return {"login": "网页扫码（passport.bilibili.com）", "real": has,
                "browse": True, "like": has, "coin": has, "comment": has,
                "share": "生成视频链接；分享=发到配置目标", "video_share": has,
                "note": "热榜作为浏览流（个性化推荐需要额外签名）" if has else "登录后点赞/投币/评论为真实操作"}
    if platform == "douyin":
        return douyin.capabilities()
    if platform == "wechat":
        return qq_wechat.capabilities()
    if platform == "onebot":
        st = onebot_client.status()
        return {"login": "OneBot v11 正向 WebSocket", "real": True, "send": True,
                "connected": bool(st.get("connected")),
                "note": "连接你已有的 OneBot 服务端（NapCat / LLOneBot / Lagrange 等）；填节点地址与授权 Token 即可，不启动、不注入任何进程"}
    return {}


def _mirror_out(platform: str, item: dict) -> dict:
    item = dict(item or {})
    for alias, canonical in MIRROR.get(platform, {}).items():
        if canonical in item and alias not in item:
            item[alias] = item[canonical]
    return item


def state() -> dict:
    data = config.get("platforms", {}) or {}
    out = {k: _mirror_out(k, v) for k, v in data.items()}
    auth = _auth_all()
    browse = {p: browse_engine.summary(p) for p in ("douyin", "bilibili")}
    return {
        "platforms": mask(out),
        "onebot": onebot_client.status(),
        "auth": {k: {kk: vv for kk, vv in (v or {}).items() if kk != "cookie"}
                 for k, v in auth.items()},
        "logged_in": {k: logged_in(k) for k in PLATFORMS},
        "capabilities": {k: capabilities(k) for k in PLATFORMS},
        "browse": browse,
        "recent_actions": browse_engine.recent(30),
        "ffmpeg": ffmpeg_tool.status(),
        "server_time": time.strftime("%Y-%m-%d %H:%M:%S"),
    }


def update(payload: dict) -> dict:
    platform = payload.get("platform")
    if platform not in PLATFORMS:
        return {"ok": False, "error": "未知平台"}
    patch = strip_masked(payload.get("patch") or {})
    patch = {ALIASES.get(k, k): v for k, v in patch.items()}
    current = config.get("platforms", {}).get(platform, {}) or {}
    config.set(f"platforms.{platform}", _deep_merge(current, patch))
    if platform == "onebot":
        try:
            if config.get("platforms.onebot.enabled"):
                onebot_client.restart()
            else:
                onebot_client.stop()
        except Exception as exc:
            log.warning("OneBot 客户端切换失败", {"err": repr(exc)[:160]})
    result = {"ok": True, **state()}
    if payload.get("test"):
        result["test"] = test(platform)
    return result


def test(platform: str) -> dict:
    try:
        result = None
        if platform == "onebot":
            result = onebot_v11.test()
        elif platform == "wechat":
            result = qq_wechat.test()
        elif platform == "bilibili":
            result = bilibili.test(_auth("bilibili").get("cookie", ""))
        elif platform == "douyin":
            result = douyin.test()
        if result is not None:
            cache = db.get_kv("platform_test") or {}
            cache[platform] = {"ok": bool(result.get("ok")), "at": time.time(),
                               "msg": str(result.get("msg", ""))[:120]}
            db.set_kv("platform_test", cache)
            return result
    except Exception as exc:
        return {"ok": False, "msg": str(exc)[:160]}
    return {"ok": False, "msg": "未知平台"}


def start_login(platform: str) -> dict:
    try:
        if platform == "bilibili":
            qr = bilibili.generate_qr()
            return {"ok": True, **qr, "message": "用哔哩哔哩 App 扫码登录"}
        if platform == "douyin":
            return douyin.start_login()
        if platform == "wechat":
            qr = qq_wechat.start_login()
            return {"ok": True, **qr, "message": "用微信扫码登录（网关模式）"}
    except Exception as exc:
        log.warning("扫码登录发起失败", {"platform": platform, "err": repr(exc)[:150]})
        return {"ok": False, "error": str(exc)[:200]}
    return {"ok": False, "error": "该平台不支持扫码登录"}


def poll_login(platform: str, key: str) -> dict:
    try:
        if platform == "bilibili":
            res = bilibili.poll_qr(key)
            if res.get("status") == "success" and res.get("cookie"):
                info = {}
                try:
                    info = bilibili.nav(res["cookie"])
                except Exception:
                    pass
                _set_auth("bilibili", {"cookie": res["cookie"], "nickname": info.get("nickname", ""),
                                       "uid": info.get("uid", ""), "at": time.time(), "mode": "qr"})
                return {"ok": True, "status": "success", **info, "message": "登录成功"}
            return {"ok": True, **res}
        if platform == "douyin":
            return {"ok": True, **douyin.poll_login(key)}
        if platform == "wechat":
            res = qq_wechat.poll_login(key)
            if res.get("status") == "success":
                _set_auth("wechat", {"wxid": res.get("wxid", ""), "at": time.time(), "mode": "gateway"})
            return {"ok": True, **res}
    except Exception as exc:
        return {"ok": False, "status": "failed", "message": str(exc)[:160]}
    return {"ok": False, "status": "failed", "message": "不支持"}


def import_cookie(platform: str, cookie: str, nickname: str = "") -> dict:
    cookie = (cookie or "").strip()
    if not cookie:
        return {"ok": False, "error": "Cookie 为空"}
    if platform == "bilibili":
        try:
            info = bilibili.nav(cookie)
        except Exception as exc:
            return {"ok": False, "error": f"Cookie 校验失败：{str(exc)[:120]}"}
        _set_auth("bilibili", {"cookie": cookie, "nickname": info.get("nickname", nickname),
                               "uid": info.get("uid", ""), "at": time.time(), "mode": "cookie"})
        return {"ok": True, **info}
    if platform == "douyin":
        _set_auth("douyin", {"cookie": cookie, "nickname": nickname, "uid": "",
                             "at": time.time(), "mode": "cookie"})
        return {"ok": True, "message": "Cookie 已保存（能否真实操作取决于签名服务）"}
    if platform == "wechat":
        _set_auth("wechat", {"wxid": cookie, "at": time.time(), "mode": "manual"})
        return {"ok": True, "message": "wxid 已保存"}
    return {"ok": False, "error": "该平台不支持 Cookie 导入"}


def logout(platform: str) -> dict:
    _set_auth(platform, None)
    if platform == "onebot":
        try:
            config.set("platforms.onebot.enabled", False)
            onebot_client.stop()
        except Exception:
            pass
    return {"ok": True, **state()}


def run_action(payload: dict) -> dict:
    platform = payload.get("platform")
    action = payload.get("action", "run")
    if platform not in ("douyin", "bilibili"):
        return {"ok": False, "error": "只有抖音/B站支持浏览调度"}
    if action == "run":
        return {**browse_engine.run_async(platform, manual=True), "browse": browse_engine.summary(platform)}
    if action == "run_sync":
        return browse_engine.run_session(platform, manual=True,
                                         max_items=int(payload.get("limit") or 0) or None)
    return {"ok": False, "error": "未知动作"}


def webhook_onebot(body: dict) -> dict:
    try:
        result = onebot_v11.handle_event(body)
        db.col("platform_events").insert({"platform": "onebot", "at": time.time(),
                                          "event": {k: v for k, v in body.items()
                                                    if k in ("post_type", "message_type", "user_id")}})
        return {"ok": True, **result}
    except Exception as exc:
        log.error("OneBot 事件处理失败", {"err": repr(exc)[:160]})
        return {"ok": False, "error": str(exc)[:160]}


def identities() -> list[dict]:
    from cross_platform_identity import cross_id_judge
    return cross_id_judge.identities()


def identity_action(payload: dict) -> dict:
    from cross_platform_identity import cross_id_judge, unified_memory_bridge
    action = payload.get("action")
    if action == "link":
        cross_id_judge.link(payload.get("id", ""), payload.get("platform", ""), payload.get("account", ""),
                            payload.get("nickname", ""))
    elif action == "unlink":
        cross_id_judge.unlink(payload.get("id", ""), payload.get("platform", ""), payload.get("account", ""))
    elif action == "merge":
        unified_memory_bridge.merge_memories(payload.get("id", ""), payload.get("accounts", []))
    elif action == "judge":
        cross_id_judge.resolve(payload.get("platform", ""), payload.get("account", ""),
                               payload.get("nickname", ""), payload.get("text", ""))
    else:
        return {"ok": False, "error": "未知操作"}
    return {"ok": True, "identities": identities()}


def send_pm(payload: dict) -> dict:
    """测试平台私信发送（不依赖浏览调度）。"""
    platform = payload.get("platform", "")
    text = (payload.get("text") or "这是一条来自 Color 的私信测试。").strip()
    to = str(payload.get("to") or "").strip()
    try:
        if platform == "douyin":
            res = douyin.send_private(to or str((config.get("platforms.douyin.share", {}) or {}).get("owner_id", "")), text)
        elif platform == "wechat":
            wxid = to or str((config.get("platforms.wechat", {}) or {}).get("wxid", ""))
            if not wxid:
                return {"ok": False, "error": "未配置 wxid"}
            res = qq_wechat.send_text(wxid, text)
        elif platform == "onebot":
            if not to:
                return {"ok": False, "error": "未填写 QQ 号"}
            res = onebot_v11.send_private(to, text)
        else:
            return {"ok": False, "error": "该平台不支持私信"}
        return {"ok": bool(res.get("ok", True)), "simulated": bool(res.get("simulated")), "detail": res}
    except Exception as exc:
        return {"ok": False, "error": str(exc)[:160]}


def _diaries() -> dict:
    from life_state_flow.diary_system import diary_gen
    return {"ok": True, "items": diary_gen.list_diaries()}


def _qr_start(payload: dict) -> dict:
    platform = payload.get("platform", "")
    res = start_login(platform)
    return {"ok": bool(res.get("ok")), **res}


def register(api):
    api.add("GET", "/api/platforms", lambda body, query: {"ok": True, **state()})
    api.add("POST", "/api/platforms", lambda body, query: update(body))
    api.add("POST", "/api/platform/qr", lambda body, query: _qr_start(body))
    api.add("GET", "/api/platform/qr/status", lambda body, query: poll_login(
        query.get("platform", ""), query.get("key", "")))
    api.add("POST", "/api/platform/cookie", lambda body, query: import_cookie(
        body.get("platform", ""), body.get("cookie", ""), body.get("nickname", "")))
    api.add("POST", "/api/platform/logout", lambda body, query: logout(body.get("platform", "")))
    api.add("POST", "/api/platform/action", lambda body, query: run_action(body))
    api.add("POST", "/api/platform/pm", lambda body, query: send_pm(body))
    api.add("GET", "/api/platform/actions", lambda body, query: {
        "ok": True, "actions": browse_engine.recent(int(query.get("limit", 40)))})
    api.add("GET", "/api/platform/ffmpeg", lambda body, query: {"ok": True, **ffmpeg_tool.status()})
    api.add("POST", "/api/onebot/event", lambda body, query: webhook_onebot(body))
    api.add("GET", "/api/identity", lambda body, query: {"ok": True, "identities": identities()})
    api.add("POST", "/api/identity", lambda body, query: identity_action(body))
    api.add("GET", "/api/diaries", lambda body, query: _diaries())
