"""插件生命周期管理。"""
from __future__ import annotations

import importlib.util
import sys
import time
import traceback
from pathlib import Path

from global_base.config import config
from global_base.database.base_db import db
from global_base.observability.logger_core import log
from global_base.utils import file_io

PLUGIN_DIR = file_io.ROOT / "plugins"

PLUGIN_HOOK_NAMES = (
    "on_start", "on_stop", "on_tick", "on_msg", "on_event",
    "on_message_received", "on_message_sent",
    "on_llm_request", "on_llm_response", "on_waiting_llm_request",
    "on_agent_begin", "on_agent_done",
    "on_using_llm_tool", "on_llm_tool_respond",
    "on_decorating_result", "after_message_sent", "on_after_message_sent",
    "on_astrbot_loaded", "on_platform_loaded",
    "on_plugin_loaded", "on_plugin_unloaded", "on_plugin_error",
    "on_environment_changed", "on_memory_created",
)


def _notify_hook(name: str, payload: dict) -> None:
    """向全局钩子注册中心安全上报插件系统事件（失败不影响插件操作）。"""
    try:
        from global_base.lifecycle_hooks import hooks
        hooks.emit(name, payload, source="plugin_manager", include_plugins=True)
    except Exception as exc:
        log.warning("插件系统事件上报失败", {"hook": name, "err": repr(exc)[:160]})


class Plugin:
    def __init__(self, name: str, path: Path, module):
        self.name = name
        self.path = path
        self.module = module
        self.meta = getattr(module, "PLUGIN", {}) or {}
        self.loaded_at = time.time()
        self.mtime = path.stat().st_mtime

    def hook(self, name: str):
        fn = getattr(self.module, name, None)
        return fn if callable(fn) else None

    def metadata(self) -> dict:
        return {"name": self.name, "version": self.meta.get("version", "1.0"),
                "description": self.meta.get("description", ""),
                "author": self.meta.get("author", ""),
                "path": str(self.path), "loaded_at": self.loaded_at}

    def info(self) -> dict:
        return {
            "name": self.name,
            "version": self.meta.get("version", "1.0"),
            "description": self.meta.get("description", ""),
            "author": self.meta.get("author", ""),
            "hooks": [h for h in PLUGIN_HOOK_NAMES if self.hook(h)],
            "enabled": manager.enabled(self.name),
            "loaded": True,
            "mtime": self.mtime,
        }


class PluginManager:
    def __init__(self):
        self.plugins: dict[str, Plugin] = {}
        self._enabled: list[str] = list(config.get("plugins.enabled", []) or [])

    def enabled(self, name: str) -> bool:
        return name in self._enabled

    def _save_enabled(self) -> None:
        config.set("plugins.enabled", self._enabled)

    def discover(self) -> list[dict]:
        file_io.ensure_dir(PLUGIN_DIR)
        found = []
        for path in sorted(PLUGIN_DIR.glob("*.py")):
            if path.name.startswith("_"):
                continue
            name = path.stem
            if name not in self.plugins:
                self.load(name)
            if name in self.plugins:
                found.append(self.plugins[name].info())
        return found

    def load(self, name: str) -> Plugin | None:
        path = PLUGIN_DIR / f"{name}.py"
        if not path.exists():
            return None
        try:
            spec = importlib.util.spec_from_file_location(f"cdl_plugin_{name}", path)
            module = importlib.util.module_from_spec(spec)
            sys.modules[f"cdl_plugin_{name}"] = module
            spec.loader.exec_module(module)
            plugin = Plugin(name, path, module)
            self.plugins[name] = plugin
            if self.enabled(name) and plugin.hook("on_start"):
                plugin.hook("on_start")()
            log.info("插件已加载", {"name": name, "version": plugin.meta.get("version", "1.0")})
            _notify_hook("on_plugin_loaded", {"metadata": plugin.metadata(), **plugin.metadata()})
            return plugin
        except Exception as exc:
            self.plugins.pop(name, None)
            sys.modules.pop(f"cdl_plugin_{name}", None)
            log.error("插件加载失败", {"name": name, "err": repr(exc)[:200]})
            _notify_hook("on_plugin_error", {
                "plugin_name": name, "handler_name": "load",
                "error": repr(exc)[:500], "traceback_text": traceback.format_exc()[-2000:],
                "traceback": traceback.format_exc()[-2000:],
            })
            return None

    def unload(self, name: str) -> None:
        plugin = self.plugins.pop(name, None)
        if not plugin:
            return
        meta = plugin.metadata()
        try:
            if plugin.hook("on_stop"):
                plugin.hook("on_stop")()
        except Exception as exc:
            log.error("插件停止异常", {"name": name, "err": repr(exc)[:200]})
            _notify_hook("on_plugin_error", {
                "plugin_name": name, "handler_name": "on_stop",
                "error": repr(exc)[:500], "traceback_text": traceback.format_exc()[-2000:],
                "traceback": traceback.format_exc()[-2000:],
            })
        finally:
            _notify_hook("on_plugin_unloaded", {"metadata": meta, **meta})

    def set_enabled(self, name: str, enabled: bool) -> dict:
        was_enabled = self.enabled(name)
        if enabled and name not in self.plugins:
            self.load(name)
        plugin = self.plugins.get(name)
        if enabled and not was_enabled:
            self._enabled.append(name)
            # 新加载的插件在 load() 时尚未启用，因此启用后再调用一次 on_start。
            if plugin and plugin.hook("on_start"):
                try:
                    plugin.hook("on_start")()
                except Exception as exc:
                    log.error("插件启动异常", {"name": name, "err": repr(exc)[:200]})
                    _notify_hook("on_plugin_error", {
                        "plugin_name": name, "handler_name": "on_start",
                        "error": repr(exc)[:500],
                        "traceback_text": traceback.format_exc()[-2000:],
                        "traceback": traceback.format_exc()[-2000:],
                    })
        elif not enabled and was_enabled:
            self._enabled.remove(name)
            if plugin and plugin.hook("on_stop"):
                try:
                    plugin.hook("on_stop")()
                except Exception as exc:
                    log.error("插件停止异常", {"name": name, "err": repr(exc)[:200]})
                    _notify_hook("on_plugin_error", {
                        "plugin_name": name, "handler_name": "on_stop",
                        "error": repr(exc)[:500],
                        "traceback_text": traceback.format_exc()[-2000:],
                        "traceback": traceback.format_exc()[-2000:],
                    })
        self._save_enabled()
        db.set_kv("plugins_state", {p: self.enabled(p) for p in self.plugins})
        log.info("插件状态变更", {"name": name, "enabled": enabled})
        return {"name": name, "enabled": enabled, "loaded": name in self.plugins}

    def reload(self, name: str) -> Plugin | None:
        self.unload(name)
        return self.load(name)

    def hot_reload(self) -> list[str]:
        if not config.get("plugins.auto_reload", True):
            return []
        reloaded = []
        for name, plugin in list(self.plugins.items()):
            try:
                mtime = plugin.path.stat().st_mtime
            except OSError:
                continue
            if mtime > plugin.mtime:
                self.reload(name)
                reloaded.append(name)
                log.info("插件热重载", {"name": name})
        return reloaded

    def on_tick(self, state: dict) -> None:
        for name in self._enabled:
            plugin = self.plugins.get(name)
            if plugin and plugin.hook("on_tick"):
                try:
                    plugin.hook("on_tick")(state)
                except Exception:
                    log.error("插件 on_tick 异常", {"name": name})

    def on_message(self, payload: dict) -> None:
        for name in self._enabled:
            plugin = self.plugins.get(name)
            if plugin and plugin.hook("on_msg"):
                try:
                    plugin.hook("on_msg")(payload)
                except Exception:
                    log.error("插件 on_msg 异常", {"name": name})

    def on_event(self, event) -> None:
        for name in self._enabled:
            plugin = self.plugins.get(name)
            if plugin and plugin.hook("on_event"):
                try:
                    plugin.hook("on_event")(event)
                except Exception:
                    log.error("插件 on_event 异常", {"name": name})

    def hook_handlers(self, name: str) -> list[tuple[str, object]]:
        """供全局 HookRegistry 调用：返回已启用插件对应的钩子函数。"""
        out = []
        for plugin_name in self._enabled:
            plugin = self.plugins.get(plugin_name)
            fn = plugin.hook(name) if plugin else None
            if fn:
                out.append((plugin_name, fn))
        return out

    def emit_hook(self, name: str, payload: dict) -> None:
        """独立调用插件钩子：走统一 HookRegistry，兼容新旧两种处理器签名。"""
        try:
            from global_base.lifecycle_hooks import hooks
            hooks.emit(name, payload)
        except Exception as exc:
            log.error("插件钩子执行失败", {"hook": name, "err": repr(exc)[:160]})


manager = PluginManager()
