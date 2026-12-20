"""插件管理：安装、启用停用、配置重载。"""
from __future__ import annotations

import re
import time
from pathlib import Path

from global_base.utils import file_io
from web_plugin_ecosystem.plugin_system.plugin_manager import PLUGIN_DIR, manager


def list_plugins() -> list[dict]:
    return manager.discover()


def install(payload: dict) -> dict:
    filename = str(payload.get("filename") or "").strip()
    content = payload.get("content")
    if not filename:
        return {"ok": False, "error": "缺少文件名"}
    if not filename.lower().endswith(".py"):
        return {"ok": False, "error": "目前只支持 .py 单文件插件（不支持 zip）"}
    if not isinstance(content, str) or not content.strip():
        return {"ok": False, "error": "插件内容为空"}
    if len(content.encode("utf-8")) > 512 * 1024:
        return {"ok": False, "error": "插件超过 512KB，已拒绝"}
    if "PLUGIN" not in content:
        return {"ok": False, "error": "看起来不是合法插件：缺少 PLUGIN 元信息"}
    name = Path(filename).stem
    name = re.sub(r"[^A-Za-z0-9_\-]", "_", name)
    if not name or name.startswith("_"):
        return {"ok": False, "error": "插件名不合法（只允许字母数字下划线）"}
    file_io.ensure_dir(PLUGIN_DIR)
    path = PLUGIN_DIR / f"{name}.py"
    if path.exists():
        backup = PLUGIN_DIR / f"{name}.bak.{int(time.time())}.py"
        try:
            path.replace(backup)
        except OSError:
            pass
    file_io.write_text(path, content)
    plugin = manager.load(name)
    if not plugin:
        return {"ok": False, "error": "插件已写入但加载失败，请检查依赖或语法"}
    if payload.get("enable"):
        manager.set_enabled(name, True)
    return {"ok": True, "installed": name, "plugins": list_plugins(),
            "message": f"插件 {name} 已安装" + (" 并启用" if payload.get("enable") else "")}


def register(api):
    def get_plugins(body, query):
        return {"ok": True, "plugins": list_plugins()}

    def post_plugins(body, query):
        action = body.get("action")
        name = body.get("name", "")
        if action == "install":
            return install(body)
        if action == "enable":
            manager.set_enabled(name, True)
        elif action == "disable":
            manager.set_enabled(name, False)
        elif action == "reload":
            manager.reload(name)
        elif action == "list":
            pass
        else:
            return {"ok": False, "error": "未知操作"}
        return {"ok": True, "plugins": list_plugins()}

    api.add("GET", "/api/plugins", get_plugins)
    api.add("POST", "/api/plugins", post_plugins)
