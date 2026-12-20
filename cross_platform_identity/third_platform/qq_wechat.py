"""微信生态对接：走第三方网关（gewechat / wechatpadpro）扫码登录与收发。

诚实说明：
- 微信官方没有面向个人号的“agent 登录”接口。AstrBot 的微信个人号同样是接
  gewechat / wechatpadpro 这类第三方网关（iPad 协议），需要你自己部署网关服务。
- 本模块按网关 HTTP API 实现：获取登录二维码、轮询登录状态、发文本/图片/视频。
  网关不部署时，这里的调用会失败，并返回明确原因，不做假成功。
"""
from __future__ import annotations

import base64
import json
import time
import urllib.parse

from global_base.config import config
from global_base.observability.logger_core import log

from .common import PlatformError, json_request, request


def cfg() -> dict:
    return config.get("platforms.wechat", {}) or {}


def _base() -> str:
    return (cfg().get("base_url") or "").strip().rstrip("/")


def _headers() -> dict:
    h = {"Content-Type": "application/json"}
    token = cfg().get("token") or ""
    if token:
        h["X-GEWE-TOKEN"] = token
        h["Authorization"] = f"Bearer {token}"
    return h


def gateway_kind() -> str:
    return (cfg().get("gateway") or "gewechat").strip().lower()


def start_login() -> dict:
    if not _base():
        raise PlatformError("未配置微信网关地址：微信个人号需要先部署 gewechat / wechatpadpro 网关")
    kind = gateway_kind()
    app_id = cfg().get("app_id") or ""
    if kind == "wechatpadpro":
        data = json_request(f"{_base()}/api/Login/GetLoginQrCode", method="POST",
                            data={"proxyUserId": app_id}, headers=_headers(), timeout=20)
        d = data.get("Data") or {}
        qr = d.get("QrCodeUrl") or d.get("QrCode") or ""
        key = app_id
    else:
        data = json_request(f"{_base()}/login/getLoginQrCode", method="POST",
                            data={"appId": app_id}, headers=_headers(), timeout=20)
        d = data.get("data") or {}
        qr = d.get("qrImgBase64") or d.get("qrData") or ""
        key = d.get("uuid") or d.get("appId") or app_id
    if not qr:
        raise PlatformError(f"网关没有返回二维码：{json.dumps(data, ensure_ascii=False)[:160]}")
    if qr.startswith("http"):
        # 有些网关给的是图片地址，这里取回并转 base64，避免前端跨域
        _s, _t, _c = request(qr, timeout=15)
        return {"ok": True, "mode": kind, "image": "data:image/png;base64," + base64.b64encode(_t.encode()).decode(),
                "key": key}
    if not qr.startswith("data:"):
        qr = "data:image/png;base64," + qr
    return {"ok": True, "mode": kind, "image": qr, "key": key}


def poll_login(key: str) -> dict:
    if not _base():
        raise PlatformError("未配置微信网关地址")
    kind = gateway_kind()
    if kind == "wechatpadpro":
        data = json_request(f"{_base()}/api/Login/CheckLogin", method="POST",
                            data={"proxyUserId": key, "uuid": key}, headers=_headers(), timeout=15)
        d = data.get("Data") or {}
        if str(d.get("status", data.get("Code"))) in ("2", "200", "True"):
            return {"status": "success", "message": "登录成功", "wxid": d.get("wxid", "")}
        return {"status": "waiting", "message": d.get("msg") or "等待扫码"}
    data = json_request(f"{_base()}/login/checkLogin?uuid={urllib.parse.quote(key)}",
                        headers=_headers(), timeout=15)
    d = data.get("data") or {}
    status = str(d.get("status", ""))
    if status in ("2", "1") and d.get("loginInfo"):
        info = d.get("loginInfo") or {}
        return {"status": "success", "message": "登录成功", "wxid": info.get("wxid", "")}
    if status == "1":
        return {"status": "scanned", "message": "已扫码，请在手机确认"}
    if data.get("ret") not in (200, 0, None):
        return {"status": "failed", "message": str(data.get("msg") or data)[:120]}
    return {"status": "waiting", "message": "等待扫码"}


def send_text(to_wxid: str, text: str) -> dict:
    if not _base():
        raise PlatformError("未配置微信网关地址")
    if gateway_kind() == "wechatpadpro":
        data = json_request(f"{_base()}/api/Message/PostText", method="POST",
                            data={"toWxid": to_wxid, "content": text}, headers=_headers(), timeout=20)
    else:
        data = json_request(f"{_base()}/message/postText", method="POST",
                            data={"appId": cfg().get("app_id", ""), "toWxid": to_wxid, "content": text},
                            headers=_headers(), timeout=20)
    return {"ok": True, "data": data}


def send_video(to_wxid: str, video_path: str) -> dict:
    if not _base():
        raise PlatformError("未配置微信网关地址")
    data = json_request(f"{_base()}/message/postVideo", method="POST",
                        data={"appId": cfg().get("app_id", ""), "toWxid": to_wxid, "videoPath": video_path},
                        headers=_headers(), timeout=60)
    return {"ok": True, "data": data}


def test() -> dict:
    started = time.time()
    if not _base():
        return {"ok": False, "msg": "未配置网关地址（微信个人号需部署 gewechat/wechatpadpro）"}
    try:
        data = json_request(f"{_base()}/login/getLoginQrCode", method="POST",
                            data={"appId": cfg().get("app_id", "")}, headers=_headers(), timeout=15)
        ok = bool((data.get("data") or {}).get("qrImgBase64") or data.get("ret") == 200)
        return {"ok": ok, "latency": round(time.time() - started, 2),
                "msg": "网关连通，可获取登录二维码" if ok else str(data)[:160]}
    except Exception as exc:
        return {"ok": False, "latency": round(time.time() - started, 2), "msg": str(exc)[:160]}


def capabilities() -> dict:
    has = bool(_base())
    return {"login": "第三方网关 gewechat/wechatpadpro", "ready": has,
            "note": "" if has else "微信官方无个人号 agent 接口，需要自建网关后才能扫码登录"}
