"""第三方平台 HTTP 公共层：统一 UA、Cookie 处理与超时重试。"""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")


class PlatformError(RuntimeError):
    pass


def request(url: str, method: str = "GET", data: dict | None = None, headers: dict | None = None,
            cookie: str = "", timeout: float = 15, form: bool = False,
            retries: int = 1) -> tuple[int, str, list[str]]:
    """返回 (status, body_text, set_cookie_list)。"""
    h = {"User-Agent": UA, "Accept": "application/json, text/plain, */*"}
    if headers:
        h.update(headers)
    if cookie:
        h["Cookie"] = cookie
    body = None
    if data is not None:
        if form:
            body = urllib.parse.urlencode(data).encode()
            h.setdefault("Content-Type", "application/x-www-form-urlencoded")
        else:
            body = json.dumps(data, ensure_ascii=False).encode()
            h["Content-Type"] = "application/json"
    last = None
    for attempt in range(retries + 1):
        try:
            req = urllib.request.Request(url, data=body, headers=h, method=method)
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                text = resp.read().decode("utf-8", "replace")
                cookies = resp.headers.get_all("Set-Cookie") or []
                return resp.status, text, list(cookies)
        except urllib.error.HTTPError as exc:
            text = exc.read().decode("utf-8", "replace")
            return exc.code, text, list(exc.headers.get_all("Set-Cookie") or [])
        except Exception as exc:
            last = exc
            if attempt < retries:
                time.sleep(0.6)
    raise PlatformError(str(last))


def json_request(*args, **kwargs) -> dict:
    status, text, _cookies = request(*args, **kwargs)
    try:
        return json.loads(text or "{}")
    except json.JSONDecodeError as exc:
        raise PlatformError(f"响应不是 JSON（HTTP {status}）: {text[:120]}") from exc


def parse_cookie_header(set_cookies: list[str]) -> str:
    """从多个 Set-Cookie 里提取 name=value，拼成请求用 Cookie 头。"""
    pairs = {}
    for item in set_cookies:
        first = item.split(";", 1)[0]
        if "=" in first:
            name, value = first.split("=", 1)
            if name.strip():
                pairs[name.strip()] = value.strip()
    return "; ".join(f"{k}={v}" for k, v in pairs.items())


def cookie_dict(cookie: str) -> dict:
    out = {}
    for part in (cookie or "").split(";"):
        if "=" in part:
            k, v = part.split("=", 1)
            out[k.strip()] = v.strip()
    return out
