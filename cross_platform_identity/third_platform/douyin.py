"""抖音适配器：扫码登录（尽力而为）、浏览流、点赞/评论/分享。

诚实说明：
- 抖音没有面向个人号的公开开放接口；网页端的扫码登录、推荐流、点赞、评论都依赖
  未公开接口与 a_bogus/X-Bogus 签名，随时可能变更或触发风控。
- 因此本模块提供三条路径，并在返回值里如实标注：
  1) 扫码登录：尝试网页端未公开二维码接口；失败则要求粘贴浏览器 Cookie。
  2) 真实动作：仅在配置了“签名服务”（第三方/自建签名代理）时可用，走该代理执行。
  3) 演示模式：无 Cookie / 无签名服务时，用本地模拟流跑通完整调度链路，动作标记
     simulated=True，不会对真实账号产生任何操作。
"""
from __future__ import annotations

import base64
import hashlib
import json
import random
import time
import urllib.parse

from global_base.config import config
from global_base.observability.logger_core import log

from .common import PlatformError, json_request, request

UA_REFERER = {"Referer": "https://www.douyin.com/", "Accept-Language": "zh-CN,zh;q=0.9"}

DEMO_TITLES = [
    "凌晨四点的便利店，和一碗热汤面", "把出租屋改成小森林，只花了 300 块",
    "猫在键盘上睡着的第 100 天", "第一次做提拉米苏，居然没翻车",
    "下雨天最适合听的老歌清单", "地铁上陌生人递来的一张纸巾",
    "在山里住了三天，手机没信号", "给妈妈打了个很长的电话",
    "手冲咖啡入门：从翻车到能喝", "城市里最难找的一家面馆",
]


def _sign_service() -> str:
    return (config.get("platforms.douyin.sign_service", "") or "").strip().rstrip("/")


def _cookie() -> str:
    from global_base.database.base_db import db
    auth = (db.get_kv("platform_auth") or {}).get("douyin") or {}
    return auth.get("cookie", "")


def auth_info() -> dict:
    from global_base.database.base_db import db
    return (db.get_kv("platform_auth") or {}).get("douyin") or {}


def save_cookie(cookie: str, nickname: str = "", uid: str = "") -> dict:
    from global_base.database.base_db import db
    auth = db.get_kv("platform_auth") or {}
    auth["douyin"] = {"cookie": cookie, "nickname": nickname, "uid": uid,
                      "at": time.time(), "mode": "cookie"}
    db.set_kv("platform_auth", auth)
    return auth["douyin"]


def start_login() -> dict:
    """尝试获取抖音扫码二维码；失败则退回 Cookie 粘贴模式（如实告知）。

    实测（2026-12）：sso.douyin.com 返回反爬 HTML，www.douyin.com/passport/web/get_qrcode
    返回风控错误 4031，都没有可直接渲染的二维码。因此默认引导 Cookie 登录。
    """
    url = ("https://sso.douyin.com/get_qrcode/?next=" + urllib.parse.quote("https://www.douyin.com/")
           + "&aid=6383&service=" + urllib.parse.quote("https://www.douyin.com"))
    try:
        status, text, cookies = request(url, headers=UA_REFERER, timeout=12)
        data = json.loads(text or "{}")
    except Exception as exc:
        log.info("抖音扫码接口不可用，改用 Cookie 登录", {"err": repr(exc)[:100]})
        return {"ok": False, "mode": "cookie",
                "message": "抖音网页登录接口返回反爬页面/风控拦截，拿不到可用二维码。"
                           "请在浏览器登录 douyin.com 后，从开发者工具复制 Cookie 粘贴到下方。"}
    payload = data.get("data") if isinstance(data.get("data"), dict) else data
    if str(payload.get("error_code") or "") == "4031":
        return {"ok": False, "mode": "cookie",
                "message": "抖音登录接口触发风控（4031），无法自动出二维码。请改用浏览器 Cookie 登录。"}
    qr_img = payload.get("qrcode") or payload.get("qrcode_base64") or ""
    qr_url = payload.get("qrcode_index_url") or payload.get("url") or ""
    token = payload.get("token") or payload.get("qrcode_token") or ""
    if qr_img:
        if not qr_img.startswith("data:"):
            qr_img = "data:image/png;base64," + qr_img
        return {"ok": True, "mode": "unofficial-web", "image": qr_img, "key": token,
                "message": "请用抖音 App 扫码（非官方接口，可能随时失效）"}
    if qr_url:
        return {"ok": True, "mode": "unofficial-web", "qr_url": qr_url, "key": token,
                "message": "请用抖音 App 扫码（非官方接口，可能随时失效）"}
    return {"ok": False, "mode": "cookie",
            "message": "抖音没有返回可用二维码（接口结构已变更）。请改用 Cookie 登录。"}


def poll_login(key: str) -> dict:
    if not key:
        return {"status": "unsupported", "message": "抖音扫码轮询不可用，请用 Cookie 登录"}
    url = "https://sso.douyin.com/check_qrconnect/?token=" + urllib.parse.quote(key)
    try:
        data = json.loads(request(url, headers=UA_REFERER, timeout=10)[1] or "{}")
    except Exception as exc:
        return {"status": "unsupported", "message": f"轮询失败：{str(exc)[:80]}"}
    status = (data.get("data") or {}).get("status") if isinstance(data.get("data"), dict) else data.get("status")
    if status in ("confirmed", "success", 2):
        return {"status": "unsupported", "message": "扫码已确认，但抖音未公开回调 Cookie，请改用 Cookie 登录"}
    return {"status": "waiting", "message": "等待扫码（若长时间无反应，请改用 Cookie）"}


def feed(limit: int = 8) -> list[dict]:
    """有签名服务时取真实推荐流；否则返回演示流（simulated）。"""
    svc = _sign_service()
    cookie = _cookie()
    if svc and cookie:
        try:
            data = json_request(f"{svc}/douyin/feed", method="POST",
                                data={"count": limit}, cookie=cookie, timeout=25)
            items = data.get("aweme_list") or data.get("data") or []
            return [_map_item(i, simulated=False) for i in items[:limit]]
        except Exception as exc:
            log.warning("抖音真实视频流失败，降级演示流", {"err": repr(exc)[:120]})
    return [_demo_item(i) for i in range(limit)]


def _demo_item(i: int) -> dict:
    seed = int(hashlib.md5(f"douyin-{i}".encode()).hexdigest()[:8], 16)
    rnd = random.Random(seed)
    title = DEMO_TITLES[i % len(DEMO_TITLES)]
    return {
        "platform": "douyin",
        "id": f"demo_{seed}",
        "title": title,
        "author": rnd.choice(["小满", "阿树", "夜航船", "三三", "老周"]),
        "duration": rnd.randint(12, 90),
        "url": "https://www.douyin.com/",
        "cover": "",
        "stats": {"view": rnd.randint(1000, 900000), "like": rnd.randint(100, 90000),
                  "comment": rnd.randint(10, 3000), "share": rnd.randint(5, 900)},
        "desc": "演示数据（未登录真实抖音时使用）",
        "simulated": True,
    }


def _map_item(item: dict, simulated: bool) -> dict:
    stats = item.get("statistics") or item.get("stats") or {}
    return {
        "platform": "douyin",
        "id": str(item.get("aweme_id") or item.get("id") or ""),
        "title": (item.get("desc") or item.get("title") or "")[:80],
        "author": ((item.get("author") or {}).get("nickname") if isinstance(item.get("author"), dict) else "") or "",
        "duration": int((item.get("video") or {}).get("duration", 0) / 1000) if item.get("video") else 0,
        "url": f"https://www.douyin.com/video/{item.get('aweme_id')}",
        "cover": ((item.get("video") or {}).get("cover") or {}).get("url_list", [""])[0] if item.get("video") else "",
        "stats": {"view": stats.get("play_count", 0), "like": stats.get("digg_count", 0),
                  "comment": stats.get("comment_count", 0), "share": stats.get("share_count", 0)},
        "desc": (item.get("desc") or "")[:120],
        "simulated": simulated,
    }


def _real_action(action: str, payload: dict) -> dict:
    svc = _sign_service()
    cookie = _cookie()
    if not svc or not cookie:
        raise PlatformError("抖音真实操作需要：登录 Cookie + 签名服务地址（未公开接口无法直接调用）")
    return json_request(f"{svc}/douyin/{action}", method="POST", data=payload, cookie=cookie, timeout=25)


def like(aweme_id: str) -> dict:
    if _sign_service() and _cookie():
        data = _real_action("like", {"aweme_id": aweme_id, "type": 1})
        if data.get("status_code") not in (0, None):
            raise PlatformError(f"抖音点赞失败: {data}")
        return {"ok": True, "simulated": False, "action": "like"}
    return {"ok": True, "simulated": True, "action": "like"}


def comment(aweme_id: str, text: str) -> dict:
    if _sign_service() and _cookie():
        data = _real_action("comment", {"aweme_id": aweme_id, "text": text})
        if data.get("status_code") not in (0, None):
            raise PlatformError(f"抖音评论失败: {data}")
        return {"ok": True, "simulated": False, "action": "comment"}
    return {"ok": True, "simulated": True, "action": "comment"}


def send_private(user_id: str, text: str, video_path: str = "") -> dict:
    if _sign_service() and _cookie():
        data = _real_action("send_msg", {"user_id": user_id, "text": text, "video": video_path})
        return {"ok": True, "simulated": False, "data": data}
    return {"ok": True, "simulated": True, "action": "send_private", "user_id": user_id}


def share_link(aweme_id: str) -> str:
    return f"https://www.douyin.com/video/{aweme_id}"


def test() -> dict:
    started = time.time()
    if _sign_service() and _cookie():
        try:
            items = feed(limit=1)
            real = bool(items) and not items[0].get("simulated")
            return {"ok": real, "latency": round(time.time() - started, 2),
                    "msg": "签名服务可用，可执行真实操作" if real else "签名服务返回异常"}
        except Exception as exc:
            return {"ok": False, "msg": str(exc)[:160]}
    return {"ok": True, "latency": round(time.time() - started, 2),
            "msg": "未配置 Cookie/签名服务：当前为演示模式（不会操作真实账号）"}


def capabilities() -> dict:
    has = bool(_cookie()) and bool(_sign_service())
    return {
        "login": "unofficial-web（可能失效）/ Cookie",
        "browse_real": has,
        "like_real": has,
        "comment_real": has,
        "share_real": has,
        "note": "" if has else "未配置签名服务时全部为演示模式，动作不会落到真实抖音账号",
    }
