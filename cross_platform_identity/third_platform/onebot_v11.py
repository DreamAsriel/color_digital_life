"""QQ 机器人协议对接（OneBot v11）：通过 OneBot 服务端收发消息。

连接方式：作为客户端主动连接 OneBot 服务端提供的正向 WebSocket（节点地址 + 授权 Token），
不启动、不注入任何 OneBot 实现；发送动作也走同一条 WebSocket。
"""
from __future__ import annotations

import base64
import time
from pathlib import Path

from global_base.config import config
from global_base.database.base_db import db
from global_base.observability.logger_core import log

from . import onebot_client


def cfg() -> dict:
    return config.get("platforms.onebot", {}) or {}


def _ok(resp: dict) -> bool:
    return (resp.get("status") == "ok" or resp.get("retcode") in (0, 1)) and resp.get("status") != "failed"


def _call(action: str, payload: dict | None = None, timeout: float = 10.0) -> dict:
    """通过已连接的 OneBot 服务端执行动作（WebSocket action + echo）。"""
    response = onebot_client.call_action(action, payload or {}, timeout=timeout)
    if isinstance(response, dict):
        response.setdefault("ok", _ok(response))
    return response


def test() -> dict:
    c = cfg()
    return onebot_client.test_connection(c.get("ws_url") or c.get("api_url", ""),
                                         str(c.get("token") or ""),
                                         str(c.get("self_id") or ""))


def send_private(user_id: str | int, text: str) -> dict:
    try:
        return _call("send_private_msg", {"user_id": user_id, "message": [{"type": "text", "data": {"text": text}}]})
    except Exception as exc:
        log.warning("OneBot 发送失败", {"err": repr(exc)[:120]})
        return {"ok": False, "error": str(exc)[:160]}


def send_group(group_id: str | int, text: str) -> dict:
    try:
        return _call("send_group_msg", {"group_id": group_id, "message": [{"type": "text", "data": {"text": text}}]})
    except Exception as exc:
        log.warning("OneBot 群消息发送失败", {"err": repr(exc)[:120]})
        return {"ok": False, "error": str(exc)[:160]}


def _image_file(image: str) -> str:
    """OneBot image 段：URL 直接透传；本地文件转 base64://（这样服务端不在本机也能收到）。"""
    image = str(image or "").strip()
    if not image:
        raise RuntimeError("图片地址为空")
    if image.startswith(("http://", "https://", "file://", "base64://")):
        return image
    from global_base.utils import file_io
    if image.startswith("/cache/"):
        p = file_io.ROOT / "data" / image.lstrip("/")
    else:
        p = file_io.ROOT / image.lstrip("/")
        if not p.exists():
            p = Path(image)
    if not p.exists():
        raise RuntimeError("图片文件不存在")
    try:
        return "base64://" + base64.b64encode(p.read_bytes()).decode("ascii")
    except OSError as exc:
        raise RuntimeError(f"读取图片失败：{exc}") from exc


def send_image(user_id: str | int, image: str, group_id: str | int | None = None) -> dict:
    """通过 OneBot v11 发送图片（私聊或群聊）。"""
    try:
        name = "send_private_msg" if group_id is None else "send_group_msg"
        target = {"user_id": user_id} if group_id is None else {"group_id": group_id}
        seg = {"type": "image", "data": {"file": _image_file(image)}}
        data = _call(name, {**target, "message": [seg]})
        return {"ok": bool(data.get("ok")), "data": data}
    except Exception as exc:
        log.warning("OneBot 图片发送失败", {"err": repr(exc)[:120]})
        return {"ok": False, "error": str(exc)[:160]}


def send_private_image(user_id: str | int, image: str) -> dict:
    return send_image(user_id, image)


def send_group_image(group_id: str | int, image: str) -> dict:
    return send_image("", image, group_id=group_id)


def send_video(user_id: str | int, path: str) -> dict:
    """通过 OneBot 发送本地视频文件。

    注意：视频段只能传本机路径，要求 OneBot 实现与程序在同一台机器（或能访问同一路径）。
    """
    try:
        return _call("send_private_msg", {"user_id": user_id,
                                          "message": [{"type": "video", "data": {"file": path}}]})
    except Exception as exc:
        log.warning("OneBot 视频发送失败", {"err": repr(exc)[:120]})
        return {"ok": False, "error": str(exc)[:160]}


def handle_event(event: dict) -> dict:
    """处理 OneBot v11 消息事件（来自 WebSocket 客户端或可选的事件上报接口）。"""
    if event.get("post_type") != "message":
        return {"ok": True, "ignored": True}
    self_id = str(event.get("self_id") or "")
    if not self_id:
        try:
            self_id = str(onebot_client.status().get("self_id") or "")
        except Exception:
            self_id = ""
    if self_id and str(event.get("user_id", "")) == self_id:
        return {"ok": True, "ignored": True}
    msg_type = event.get("message_type", "private")
    user_id = str(event.get("user_id", ""))
    group_id = str(event.get("group_id", "")) if msg_type == "group" else ""
    sender = event.get("sender", {}) or {}
    nickname = sender.get("nickname") or sender.get("card") or ""
    raw = event.get("message")
    text = ""
    if isinstance(raw, str):
        text = raw
    else:
        for seg in raw or []:
            if isinstance(seg, dict) and seg.get("type") == "text":
                text += (seg.get("data", {}) or {}).get("text", "")
    if not text:
        return {"ok": True, "ignored": True}

    from global_base.auth import access_control
    verdict = access_control.check("qq", user_id, nickname=nickname, is_group=bool(group_id))
    if not verdict.get("allow"):
        db.col("platform_messages").insert({"platform": "onebot", "user_id": user_id, "group_id": group_id,
                                            "nickname": nickname, "text": text, "at": time.time(),
                                            "blocked": verdict.get("reason")})
        return {"ok": True, "blocked": True, "reason": verdict.get("reason")}

    from cross_platform_identity import unified_memory_bridge
    from core_basic_capability.decision_system import wording_decide
    uid = unified_memory_bridge.identity_user_id("onebot", user_id, nickname, text)
    db.col("platform_messages").insert({"platform": "onebot", "user_id": user_id, "group_id": group_id,
                                        "nickname": nickname, "text": text, "at": time.time()})
    result = wording_decide.respond(text, user_id=uid, channel="group" if group_id else "private")
    reply = result.get("reply") or ""
    if reply:
        if group_id:
            send_group(group_id, reply)
        else:
            send_private(user_id, reply)
    return {"ok": True, "reply": reply, "identity": uid}
