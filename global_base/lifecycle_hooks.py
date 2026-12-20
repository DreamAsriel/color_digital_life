"""AstrBot 风格的生命周期钩子。

支持同步/异步处理器、优先级以及插件处理器。钩子事件对象统一为
``HookEvent(name, payload, timestamp)``。处理器可以直接修改 ``event.payload``，
也可以返回 dict 合并进 payload。
"""
from __future__ import annotations

import asyncio
import inspect
import threading
import time
import traceback
from dataclasses import dataclass, field
from typing import Any, Callable

from .observability.logger_core import log

# 前一组是 AstrBot 事件钩子名（after_message_sent 无 on_ 前缀，与官方一致），
# 后一组是 Color 数字生命原有/扩展的生命周期事件。
HOOK_NAMES = (
    "on_astrbot_loaded", "on_platform_loaded",
    "on_waiting_llm_request", "on_llm_request", "on_llm_response",
    "on_agent_begin", "on_agent_done",
    "on_using_llm_tool", "on_llm_tool_respond",
    "on_decorating_result", "after_message_sent",
    "on_plugin_loaded", "on_plugin_unloaded", "on_plugin_error",
    "on_start", "on_stop", "on_tick", "on_msg", "on_event",
    "on_message_received", "on_message_sent",
    "on_after_message_sent", "on_environment_changed", "on_memory_created",
)


@dataclass
class HookEvent:
    name: str
    payload: dict = field(default_factory=dict)
    timestamp: float = field(default_factory=time.time)

    def __getattr__(self, key: str) -> Any:
        """让 AstrBot 风格插件可以用 event.message_str 等字段直接读取上下文。"""
        if key in self.payload:
            return self.payload[key]
        raise AttributeError(key)

    def get_message_str(self) -> str:
        return str(self.payload.get("message_str") or self.payload.get("text") or "")

    def get_sender_id(self) -> str:
        return str(self.payload.get("sender_id") or self.payload.get("user_id") or "")

    def get_session_id(self) -> str:
        return str(self.payload.get("session_id") or "")

    def get_group_id(self) -> str:
        return str(self.payload.get("group_id") or "")

    def get_platform_name(self) -> str:
        return str(self.payload.get("platform") or "")

    def is_private_chat(self) -> bool:
        return bool(self.payload.get("is_private", False))


class _AttrProxy:
    """AstrBot 参数对象的轻量属性代理；读写都同步回底层 payload 字典。"""
    def __init__(self, data: Any):
        object.__setattr__(self, "_data", data if isinstance(data, dict) else {})

    @staticmethod
    def _wrap(value: Any) -> Any:
        return _AttrProxy(value) if isinstance(value, dict) else value

    def __getattr__(self, name: str) -> Any:
        data = object.__getattribute__(self, "_data")
        if name in data:
            return self._wrap(data[name])
        raise AttributeError(name)

    def __setattr__(self, name: str, value: Any) -> None:
        object.__getattribute__(self, "_data")[name] = value

    def __getitem__(self, key: str) -> Any:
        return self._wrap(object.__getattribute__(self, "_data")[key])

    def __setitem__(self, key: str, value: Any) -> None:
        object.__getattribute__(self, "_data")[key] = value

    def get(self, key: str, default: Any = None) -> Any:
        return self._wrap(object.__getattribute__(self, "_data").get(key, default))

    def __contains__(self, key: str) -> bool:
        return key in object.__getattribute__(self, "_data")

    def __iter__(self):
        return iter(object.__getattribute__(self, "_data"))

    def __len__(self) -> int:
        return len(object.__getattribute__(self, "_data"))

    def keys(self):
        return object.__getattribute__(self, "_data").keys()

    def items(self):
        return object.__getattribute__(self, "_data").items()

    def __repr__(self) -> str:
        return repr(object.__getattribute__(self, "_data"))


def _astrbot_args(name: str, event: HookEvent) -> tuple:
    """按 AstrBot 官方事件签名组装参数（未实现的事件只传 event）。"""
    p = event.payload
    if name in ("on_plugin_loaded", "on_plugin_unloaded"):
        meta = p.get("metadata") or {k: v for k, v in p.items() if k != "metadata"}
        return (_AttrProxy(meta),)
    if name == "on_plugin_error":
        return (event, p.get("plugin_name", ""), p.get("handler_name", ""),
                p.get("error", ""), p.get("traceback_text") or p.get("traceback", ""))
    if name == "on_llm_request":
        return (event, _AttrProxy(p))
    if name == "on_llm_response":
        return (event, _AttrProxy(p.get("response") or {}))
    if name == "on_agent_begin":
        return (event, _AttrProxy(p.get("run_context") or {}))
    if name == "on_agent_done":
        return (event, _AttrProxy(p.get("run_context") or {}), _AttrProxy(p.get("response") or {}))
    if name == "on_using_llm_tool":
        return (event, p.get("tool"), _AttrProxy(p.get("tool_args") or {}))
    if name == "on_llm_tool_respond":
        return (event, p.get("tool"), _AttrProxy(p.get("tool_args") or {}),
                _AttrProxy(p.get("tool_result") or {}))
    return (event,)


def _run_handler(fn: Callable, event: HookEvent, plugin_legacy_payload: bool = False) -> Any:
    """执行处理器。

    内置/装饰器处理器接收 HookEvent；旧式插件处理器（代码里写的是
    ``def on_msg(payload)``）历史上接收的是 payload dict，因此这里按参数
    名做兼容：首参名为 event/ev/e 时按 AstrBot 官方事件签名传入事件与
    附加参数（req/run_context/response 等，AstrBot 风格），其余传 payload。
    零参处理器（如 on_start()）直接调用。
    """
    args: tuple = ()
    if plugin_legacy_payload:
        try:
            all_params = list(inspect.signature(fn).parameters.values())
        except (TypeError, ValueError):
            all_params = []
        positional = [p for p in all_params
                      if p.kind in (inspect.Parameter.POSITIONAL_ONLY,
                                    inspect.Parameter.POSITIONAL_OR_KEYWORD)]
        has_varargs = any(p.kind == inspect.Parameter.VAR_POSITIONAL for p in all_params)
        first = positional[0] if positional else None
        astrbot_style = bool(first and (
            first.name in ("event", "ev", "e") or "HookEvent" in str(first.annotation)
            or (event.name in ("on_plugin_loaded", "on_plugin_unloaded")
                and first.name in ("metadata", "meta"))
        ))
        if astrbot_style:
            full_args = _astrbot_args(event.name, event)
            args = full_args if has_varargs else full_args[:len(positional)]
        elif positional:
            args = (event.payload,)
    else:
        args = (event,)
    if inspect.iscoroutinefunction(fn):
        return asyncio.run(fn(*args))
    result = fn(*args)
    if inspect.isawaitable(result):
        return asyncio.run(result)
    return result


class HookRegistry:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._handlers: dict[str, list[dict]] = {}
        self._builtins_ready = False
        self._seq = 0

    def register(self, name: str, handler: Callable, priority: int = 50,
                 source: str = "builtin", once: bool = False) -> dict:
        if not callable(handler):
            raise TypeError("hook handler must be callable")
        with self._lock:
            self._seq += 1
            item = {"id": self._seq, "handler": handler, "priority": int(priority),
                    "source": source, "once": bool(once), "registered_at": time.time()}
            self._handlers.setdefault(name, []).append(item)
            self._handlers[name].sort(key=lambda x: -x["priority"])
            return item

    def unregister(self, name: str, source: str | None = None) -> int:
        with self._lock:
            items = self._handlers.get(name, [])
            if source is None:
                n = len(items)
                self._handlers[name] = []
                return n
            keep = [i for i in items if i["source"] != source]
            removed = len(items) - len(keep)
            self._handlers[name] = keep
            return removed

    def ensure_builtins(self) -> None:
        """注册内置上下文注入器（幂等）。"""
        if self._builtins_ready:
            return
        with self._lock:
            if self._builtins_ready:
                return
            self._builtins_ready = True
        try:
            from core_basic_capability import context_injection
            context_injection.install()
        except Exception as exc:
            log.warning("上下文注入钩子注册失败", {"err": repr(exc)[:200]})

    def handlers_for(self, name: str) -> list[dict]:
        with self._lock:
            return list(self._handlers.get(name, []))

    def emit(self, name: str, payload: dict | None = None, source: str = "system",
             include_plugins: bool = True) -> HookEvent:
        event = HookEvent(name=name, payload=payload if payload is not None else {})
        for item in self.handlers_for(name):
            try:
                result = _run_handler(item["handler"], event)
                if isinstance(result, dict):
                    event.payload.update(result)
                if item["once"]:
                    self.unregister_item(name, item["id"])
            except Exception as exc:
                log.warning("生命周期钩子异常", {"hook": name, "source": item.get("source"), "err": repr(exc)[:200]})
        if include_plugins:
            try:
                from web_plugin_ecosystem.plugin_system.plugin_manager import manager
                plugin_handlers = manager.hook_handlers(name)
            except Exception:
                plugin_handlers = []
            for owner, fn in plugin_handlers:
                try:
                    result = _run_handler(fn, event, plugin_legacy_payload=True)
                    if isinstance(result, dict):
                        event.payload.update(result)
                except Exception as exc:
                    log.warning("插件钩子异常", {"hook": name, "plugin": owner, "err": repr(exc)[:200]})
                    # 通知插件错误钩子；on_plugin_error 自身异常时不再递归上报。
                    if name != "on_plugin_error":
                        self.emit("on_plugin_error", {
                            "plugin_name": owner, "handler_name": name,
                            "error": repr(exc)[:300], "traceback": traceback.format_exc()[-2000:],
                        }, include_plugins=True)
        return event

    def unregister_item(self, name: str, item_id: int) -> None:
        with self._lock:
            self._handlers[name] = [i for i in self._handlers.get(name, []) if i["id"] != item_id]

    def status(self) -> dict:
        return {
            "builtins_ready": self._builtins_ready,
            "hooks": {name: [{"source": i["source"], "priority": i["priority"], "once": i["once"]}
                             for i in items]
                      for name, items in self._handlers.items()},
        }


hooks = HookRegistry()


def hook(name: str, priority: int = 50):
    """AstrBot 风格的装饰器注册方式。"""
    def deco(fn: Callable):
        hooks.register(name, fn, priority=priority, source=getattr(fn, "__module__", "custom"))
        return fn
    return deco


__all__ = ["HookEvent", "HookRegistry", "hooks", "hook", "HOOK_NAMES"]
