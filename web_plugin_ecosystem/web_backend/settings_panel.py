"""系统最终设置：账号、安全、维护、关于。"""
from __future__ import annotations

import os
from pathlib import Path

from global_base import backup_recovery
from global_base.auth import auth_core
from global_base.config import config
from global_base.database.base_db import db
from global_base.observability import audit
from global_base.observability.logger_core import log
from global_base.utils import file_io


def _deep(base: dict, patch: dict) -> dict:
    out = dict(base or {})
    for k, v in (patch or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep(out[k], v)
        else:
            out[k] = v
    return out


def state() -> dict:
    data_dir = file_io.ROOT / "data"
    cache_dir = data_dir / "cache"
    return {
        "account": {"username": config.get("auth.username", "admin"), "need_setup": auth_core.need_setup()},
        "security": config.get("security", {}),
        "audit": audit.list_logs(60),
        "maintenance": {
            "backups": backup_recovery.list_backups(),
            "data_size": file_io.dir_size(data_dir),
            "cache_size": file_io.dir_size(cache_dir),
            "db": db.stats(),
        },
        "about": {
            "name": "color_digital_life",
            "display_name": "Color 数字生命",
            "version": config.get("project.version", "1.0.0"),
            "build": config.get("project.build", ""),
            "stack": ["Python 3.12（便携运行时）", "原生 WebUI（无构建）", "JSON 持久化 + 向量检索", "Windows SAPI 语音", "ffmpeg n9.1"],
            "modules": ["全局底座", "核心能力", "生命状态流转", "跨平台身份", "WebUI 与插件"],
            "changelog": [
                "1.0.0 生命闭环：情绪/精力/饥饿/睡眠/梦境/日记/离线推演",
                "1.0.0 记忆星图：向量召回 + 重排序 + 衰减与合并",
                "1.0.0 虚拟环境：情绪色调联动、事件注入、快照回放、房间布置",
                "3.0.1 访问控制、表达中心、安全审计、主题切换、平台扫码与自动浏览",
            ],
        },
    }


def handle(payload: dict) -> dict:
    action = payload.get("action")
    if action == "password":
        result = auth_core.change_password(payload.get("old", ""), payload.get("new", ""),
                                           token=str(payload.get("_auth_token") or ""))
        # auth_core 内部已写审计记录
        return {**result, **state()} if result.get("ok") else result
    if action == "security":
        current = config.get("security", {}) or {}
        config.set("security", _deep(current, payload.get("patch") or {}))
        audit.record("更新安全设置", str(payload.get("patch", ""))[:160])
        return {"ok": True, **state()}
    if action == "clear_sessions":
        auth_core.revoke_all()
        audit.record("重置所有会话令牌", level="warning")
        return {"ok": True, **state()}
    if action == "backup":
        meta = backup_recovery.create(payload.get("note", "手动备份"))
        audit.record("创建备份", meta.get("name", ""))
        return {"ok": True, "backup": meta, **state()}
    if action == "restore":
        result = backup_recovery.restore(payload.get("name", ""))
        audit.record("从备份恢复", payload.get("name", ""), level="warning")
        return {**result, **state()}
    if action == "clear_cache":
        removed = 0
        cache = file_io.ROOT / "data" / "cache"
        for base, dirs, files in os.walk(cache):
            for f in files:
                try:
                    (Path(base) / f).unlink()
                    removed += 1
                except OSError:
                    pass
        audit.record("清理缓存", f"删除 {removed} 个文件")
        return {"ok": True, "removed": removed, **state()}
    if action == "reset_logs":
        log.clear()
        audit.record("清空运行日志")
        return {"ok": True, **state()}
    if action == "restart":
        return {"ok": False, "error": "请关闭启动窗口后重新运行 start.bat"}
    return {"ok": False, "error": "未知操作"}


def register(api):
    api.add("GET", "/api/settings", lambda body, query: {"ok": True, **state()})
    api.add("POST", "/api/settings", lambda body, query: handle(body))
