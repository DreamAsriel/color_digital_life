"""B 站（bilibili）适配器：扫码登录、推荐流、点赞、投币、评论、分享。

说明：B 站这些接口是网页端公开接口，带登录 Cookie 即可用；不保证长期不变。
"""
from __future__ import annotations

import hashlib
import time
import urllib.parse

from global_base.observability.logger_core import log

from .common import PlatformError, cookie_dict, json_request, parse_cookie_header, request

UA_REFERER = {"Referer": "https://www.bilibili.com/"}


def generate_qr() -> dict:
    data = json_request("https://passport.bilibili.com/x/passport-login/web/qrcode/generate"
                        "?source=main-fe-header", headers=UA_REFERER)
    if data.get("code") != 0:
        raise PlatformError(f"B站二维码获取失败: {data.get('message')}")
    d = data.get("data") or {}
    return {"qr_url": d.get("url", ""), "key": d.get("qrcode_key", ""), "mode": "official-web"}


def poll_qr(key: str) -> dict:
    data = json_request("https://passport.bilibili.com/x/passport-login/web/qrcode/poll"
                        f"?qrcode_key={urllib.parse.quote(key)}&source=main-fe-header", headers=UA_REFERER)
    d = data.get("data") or {}
    code = d.get("code")
    if code == 0:
        # 成功时 cookie 在响应的 Set-Cookie 里
        _status, _text, cookies = request(
            "https://passport.bilibili.com/x/passport-login/web/qrcode/poll"
            f"?qrcode_key={urllib.parse.quote(key)}&source=main-fe-header", headers=UA_REFERER)
        cookie = parse_cookie_header(cookies)
        if not cookie and d.get("url"):
            q = urllib.parse.parse_qs(urllib.parse.urlparse(d["url"]).query)
            parts = []
            for k, v in q.items():
                if k in ("SESSDATA", "bili_jct", "DedeUserID", "DedeUserID__ckMd5"):
                    parts.append(f"{k}={v[0]}")
            cookie = "; ".join(parts)
        return {"status": "success", "cookie": cookie, "message": "登录成功"}
    if code == 86101:
        return {"status": "waiting", "message": "等待扫码"}
    if code == 86090:
        return {"status": "scanned", "message": "已扫码，请在手机上确认"}
    if code == 86038:
        return {"status": "expired", "message": "二维码已过期"}
    return {"status": "waiting", "message": d.get("message") or "等待扫码"}


def nav(cookie: str) -> dict:
    data = json_request("https://api.bilibili.com/x/web-interface/nav", cookie=cookie, headers=UA_REFERER)
    d = data.get("data") or {}
    if not d.get("isLogin"):
        raise PlatformError("B站 Cookie 无效或已过期")
    return {"uid": d.get("mid"), "nickname": d.get("uname"), "avatar": d.get("face", "")}


def feed(cookie: str = "", limit: int = 8) -> list[dict]:
    """热门榜单作为可用的浏览流（个性化推荐流需要额外签名）。"""
    data = json_request("https://api.bilibili.com/x/web-interface/ranking/v2?rid=0&type=all",
                        cookie=cookie, headers=UA_REFERER, timeout=20)
    if data.get("code") != 0:
        raise PlatformError(f"B站视频流获取失败: {data.get('message')}")
    items = (data.get("data") or {}).get("list") or []
    out = []
    for v in items[:limit]:
        stat = v.get("stat") or {}
        out.append({
            "platform": "bilibili",
            "id": v.get("bvid"),
            "aid": v.get("aid"),
            "title": v.get("title", ""),
            "author": (v.get("owner") or {}).get("name", ""),
            "duration": v.get("duration", 0),
            "url": f"https://www.bilibili.com/video/{v.get('bvid')}",
            "cover": v.get("pic", ""),
            "stats": {"view": stat.get("view", 0), "like": stat.get("like", 0),
                      "coin": stat.get("coin", 0), "reply": stat.get("reply", 0),
                      "share": stat.get("share", 0)},
            "desc": v.get("desc", "")[:120],
            "simulated": False,
        })
    return out


def _csrf(cookie: str) -> str:
    return cookie_dict(cookie).get("bili_jct", "")


def like(cookie: str, aid: int, on: bool = True) -> dict:
    data = json_request("https://api.bilibili.com/x/web-interface/archive/like",
                        method="POST", form=True,
                        data={"aid": aid, "like": 1 if on else 0, "csrf": _csrf(cookie)},
                        cookie=cookie, headers=UA_REFERER)
    if data.get("code") != 0:
        raise PlatformError(f"B站点赞失败: {data.get('message')}")
    return {"ok": True, "action": "like", "simulated": False}


def coin(cookie: str, aid: int, count: int = 1) -> dict:
    data = json_request("https://api.bilibili.com/x/web-interface/coin/add",
                        method="POST", form=True,
                        data={"aid": aid, "multiply": max(1, min(2, count)), "select_like": 0,
                              "csrf": _csrf(cookie)},
                        cookie=cookie, headers=UA_REFERER)
    if data.get("code") != 0:
        raise PlatformError(f"B站投币失败: {data.get('message')}")
    return {"ok": True, "action": "coin", "simulated": False}


def comment(cookie: str, aid: int, message: str) -> dict:
    data = json_request("https://api.bilibili.com/x/v2/reply/add",
                        method="POST", form=True,
                        data={"oid": aid, "type": 1, "message": message, "plat": 1,
                              "csrf": _csrf(cookie)},
                        cookie=cookie, headers=UA_REFERER)
    if data.get("code") != 0:
        raise PlatformError(f"B站评论失败: {data.get('message')}")
    rpid = ((data.get("data") or {}).get("rpid_str") or "")
    return {"ok": True, "action": "comment", "rpid": rpid, "simulated": False}


def share_link(bvid: str) -> str:
    """B 站没有公开的“转发”接口，这里生成可分享的短链/长链。"""
    return f"https://www.bilibili.com/video/{bvid}"


def _cid(bvid: str, cookie: str = "") -> int:
    data = json_request(f"https://api.bilibili.com/x/player/pagelist?bvid={bvid}",
                        cookie=cookie, headers=UA_REFERER)
    pages = data.get("data") or []
    return int(pages[0].get("cid", 0)) if pages else 0


def download(bvid: str, dst: str, cookie: str = "") -> dict:
    """下载 B 站视频（公开接口，仅 480P/360P；失败会给出原因）。"""
    cid = _cid(bvid, cookie)
    if not cid:
        raise PlatformError("拿不到 cid，可能是番剧/付费内容")
    data = json_request(f"https://api.bilibili.com/x/player/playurl?bvid={bvid}&cid={cid}"
                        "&qn=64&fnval=1&fourk=0", cookie=cookie, headers=UA_REFERER)
    d = data.get("data") or {}
    durl = d.get("durl") or []
    if not durl:
        raise PlatformError(f"B站未返回可下载地址（可能需要大会员/登录）：{data.get('message')}")
    url = durl[0].get("url", "")
    if not url:
        raise PlatformError("下载地址为空")
    import os
    import shutil
    from pathlib import Path
    Path(dst).parent.mkdir(parents=True, exist_ok=True)
    req = __import__("urllib.request", fromlist=["Request"]).Request(
        url, headers={"User-Agent": "Mozilla/5.0", "Referer": "https://www.bilibili.com/"})
    with __import__("urllib.request", fromlist=["urlopen"]).urlopen(req, timeout=120) as resp, open(dst, "wb") as f:
        shutil.copyfileobj(resp, f)
    return {"ok": True, "path": dst, "size": os.path.getsize(dst)}


def watch_report(cookie: str, aid: int, bvid: str) -> dict:
    """上报观看进度，让“刷过”的痕迹出现在历史记录里（尽力而为）。"""
    try:
        data = json_request("https://api.bilibili.com/x/v2/history/report",
                            method="POST", form=True,
                            data={"aid": aid, "cid": 0, "progress": 0, "csrf": _csrf(cookie)},
                            cookie=cookie, headers=UA_REFERER)
        return {"ok": data.get("code") == 0}
    except Exception as exc:
        log.debug("B站观看上报失败", {"err": repr(exc)[:100]})
        return {"ok": False}


def test(cookie: str = "") -> dict:
    started = time.time()
    try:
        if cookie:
            info = nav(cookie)
            return {"ok": True, "latency": round(time.time() - started, 2),
                    "msg": f"已登录：{info.get('nickname')}（UID {info.get('uid')}）"}
        feed(limit=1)
        return {"ok": True, "latency": round(time.time() - started, 2), "msg": "接口连通（未登录）"}
    except Exception as exc:
        return {"ok": False, "latency": round(time.time() - started, 2), "msg": str(exc)[:160]}


def signature_example() -> str:
    return hashlib.md5(b"bilibili").hexdigest()[:8]
