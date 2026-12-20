"""鉴权、会话与权限控制。"""
from __future__ import annotations

import hashlib
import hmac
import secrets
import time
from pathlib import Path

from ..config import config
from ..database.base_db import db

INITIAL_PASSWORD_FILE = Path(__file__).resolve().parents[2] / "data" / "initial_password.txt"
_PASSWORD_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnpqrstuvwxyz23456789"


def _hash(password: str, salt: str = "") -> str:
    salt = salt or secrets.token_hex(8)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 120000).hex()
    return f"{salt}${digest}"


def _verify(password: str, stored: str) -> bool:
    if not stored:
        return False
    try:
        salt, digest = stored.split("$", 1)
    except ValueError:
        return False
    calc = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 120000).hex()
    return hmac.compare_digest(calc, digest)


def _generate_password(length: int = 14) -> str:
    while True:
        pw = "".join(secrets.choice(_PASSWORD_ALPHABET) for _ in range(length))
        if (any(c.islower() for c in pw) and any(c.isupper() for c in pw)
                and any(c.isdigit() for c in pw)):
            return pw


def _write_initial_password(password: str) -> None:
    INITIAL_PASSWORD_FILE.parent.mkdir(parents=True, exist_ok=True)
    INITIAL_PASSWORD_FILE.write_text(
        "Color 数字生命 WebUI 首次登录随机密码\n"
        "====================================\n"
        f"用户名：{config.get('auth.username', 'admin')}\n"
        f"初始密码：{password}\n\n"
        "登录后必须立即修改密码；修改成功后本文件自动删除。\n",
        encoding="utf-8")


def ensure_initial_password() -> dict:
    """首次启动或初始密码文件丢失时生成随机密码。返回密码仅用于启动控制台提示。"""
    stored = config.get("auth.password_hash", "")
    must = bool(config.get("auth.must_change_password", False))
    generated = None
    if not stored or (must and not INITIAL_PASSWORD_FILE.exists()):
        generated = _generate_password()
        config.set("auth.password_hash", _hash(generated))
        config.set("auth.must_change_password", True)
        must = True
        _write_initial_password(generated)
        # 旧会话不应绕过首次强制改密。
        db.set_kv("sessions", {})
    elif not stored:
        must = True
    if stored and not config.get("auth.must_change_password", None):
        # 保留已有安装的密码状态；新安装没有该键时强制改密。
        pass
    return {"generated": bool(generated), "password": generated,
            "must_change": bool(config.get("auth.must_change_password", must)),
            "path": str(INITIAL_PASSWORD_FILE) if config.get("auth.must_change_password", must) else ""}


def must_change(token: str = "") -> bool:
    if not config.get("auth.must_change_password", False):
        return False
    if token:
        item = (db.get_kv("sessions") or {}).get(token) or {}
        if item and item.get("must_change") is False:
            return False
    return True


def need_setup() -> bool:
    return not bool(config.get("auth.password_hash"))


def _attempts() -> dict:
    return db.get_kv("login_attempts") or {}


def _save_attempts(data: dict) -> None:
    db.set_kv("login_attempts", data)


def lock_state(ip: str = "local") -> dict:
    data = _attempts().get(ip) or {}
    now = time.time()
    return {"locked": float(data.get("locked_until", 0)) > now,
            "locked_until": data.get("locked_until", 0),
            "count": data.get("count", 0)}


def login(password: str, ip: str = "local") -> dict:
    sec = config.get("security", {}) or {}
    max_attempts = int(sec.get("login_max_attempts", 5))
    lock_min = float(sec.get("login_lock_minutes", 15))
    lock = lock_state(ip)
    if lock["locked"]:
        remain = int(lock["locked_until"] - time.time())
        return {"ok": False, "error": f"尝试次数过多，已锁定，请 {remain} 秒后再试"}
    if not _verify(password, config.get("auth.password_hash", "")):
        attempts = _attempts()
        entry = attempts.get(ip) or {"count": 0}
        entry["count"] = int(entry.get("count", 0)) + 1
        if entry["count"] >= max_attempts:
            entry["locked_until"] = time.time() + lock_min * 60
            entry["count"] = 0
        attempts[ip] = entry
        _save_attempts(attempts)
        time.sleep(0.4)
        if entry.get("locked_until"):
            return {"ok": False, "error": f"密码错误次数过多，已锁定 {int(lock_min)} 分钟"}
        left = max(0, max_attempts - int(entry.get("count", 0)))
        return {"ok": False, "error": f"密码错误（还可尝试 {left} 次）"}
    attempts = _attempts()
    attempts.pop(ip, None)
    _save_attempts(attempts)
    token = secrets.token_urlsafe(24)
    sessions = db.get_kv("sessions") or {}
    now = time.time()
    sessions = {k: v for k, v in sessions.items() if v.get("expires", 0) > now}
    hours = float(sec.get("session_hours") or config.get("auth.session_hours", 72))
    must = bool(config.get("auth.must_change_password", False))
    sessions[token] = {"created": now, "expires": now + hours * 3600, "must_change": must}
    db.set_kv("sessions", sessions)
    try:
        from ..observability import audit
        audit.record("登录成功", f"来源 {ip}" + ("（须修改初始密码）" if must else ""))
    except Exception:
        pass
    return {"ok": True, "token": token, "username": config.get("auth.username", "admin"),
            "must_change_password": must, "initial_password_file": str(INITIAL_PASSWORD_FILE) if must else ""}


def logout(token: str) -> None:
    sessions = db.get_kv("sessions") or {}
    sessions.pop(token, None)
    db.set_kv("sessions", sessions)


def check(token: str) -> bool:
    if not token:
        return False
    sessions = db.get_kv("sessions") or {}
    item = sessions.get(token)
    if not item:
        return False
    if item.get("expires", 0) < time.time():
        sessions.pop(token, None)
        db.set_kv("sessions", sessions)
        return False
    return True


def change_password(old: str, new: str, token: str = "") -> dict:
    if not _verify(old, config.get("auth.password_hash", "")):
        return {"ok": False, "error": "原密码错误"}
    if len(new or "") < 8:
        return {"ok": False, "error": "新密码至少 8 位"}
    if old == new:
        return {"ok": False, "error": "新密码不能与原密码相同"}
    config.set("auth.password_hash", _hash(new))
    config.set("auth.must_change_password", False)
    try:
        if INITIAL_PASSWORD_FILE.exists():
            INITIAL_PASSWORD_FILE.unlink()
    except OSError:
        pass
    sessions = db.get_kv("sessions") or {}
    now = time.time()
    if token and token in sessions and sessions[token].get("expires", 0) > now:
        # 仅保留当前登录会话，其他设备上的会话全部失效。
        sessions = {token: {**sessions[token], "must_change": False}}
    else:
        sessions = {}
    db.set_kv("sessions", sessions)
    try:
        from ..observability import audit
        audit.record("修改登录密码", "初始密码已失效" if token else "所有会话已重置")
    except Exception:
        pass
    return {"ok": True, "token_kept": bool(token and token in sessions)}


def revoke_all() -> None:
    db.set_kv("sessions", {})
