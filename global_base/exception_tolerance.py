"""全链路异常容错：超时、重试、降级兜底。"""
from __future__ import annotations

import functools
import threading
import time
from typing import Callable

from .observability.logger_core import log


def retry(times: int = 2, delay: float = 0.6, backoff: float = 2.0, exceptions=(Exception,)):
    def deco(fn):
        @functools.wraps(fn)
        def wrapper(*args, **kwargs):
            wait = delay
            last = None
            for attempt in range(times + 1):
                try:
                    return fn(*args, **kwargs)
                except exceptions as exc:
                    last = exc
                    if attempt >= times:
                        break
                    log.warning(f"{fn.__name__} 第 {attempt + 1} 次失败，{wait:.1f}s 后重试", {"err": repr(exc)})
                    time.sleep(wait)
                    wait *= backoff
            raise last
        return wrapper
    return deco


def with_timeout(seconds: float, fallback=None, label: str = ""):
    """在线程中执行，超时返回兜底值（无法强杀线程，仅放弃等待）。"""
    def deco(fn):
        @functools.wraps(fn)
        def wrapper(*args, **kwargs):
            box = {}

            def run():
                try:
                    box["value"] = fn(*args, **kwargs)
                except Exception as exc:
                    box["error"] = exc

            t = threading.Thread(target=run, daemon=True)
            t.start()
            t.join(seconds)
            if t.is_alive():
                log.warning(f"调用超时 {label or fn.__name__} ({seconds}s)，使用兜底", {})
                return fallback
            if "error" in box:
                raise box["error"]
            return box.get("value", fallback)
        return wrapper
    return deco


def safe(default=None, label: str = ""):
    def deco(fn):
        @functools.wraps(fn)
        def wrapper(*args, **kwargs):
            try:
                return fn(*args, **kwargs)
            except Exception as exc:
                log.error(f"{label or fn.__name__} 执行失败，已降级", {"err": repr(exc)})
                return default
        return wrapper
    return deco


def guard(fn: Callable, *args, default=None, label: str = "", **kwargs):
    try:
        return fn(*args, **kwargs)
    except Exception as exc:
        log.error(f"{label or getattr(fn, '__name__', 'call')} 异常", {"err": repr(exc)})
        return default
