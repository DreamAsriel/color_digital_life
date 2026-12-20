"""全局事件总线：发布/订阅，解耦各模块。"""
from __future__ import annotations

import threading
import time
from collections import deque
from typing import Callable

from .events import Event


class EventBus:
    def __init__(self, history: int = 300):
        self._subs: dict[str, list[Callable[[Event], None]]] = {}
        self._lock = threading.RLock()
        self.history: deque[Event] = deque(maxlen=history)
        self.published = 0

    def subscribe(self, event_type: str, handler: Callable[[Event], None]) -> None:
        with self._lock:
            self._subs.setdefault(event_type, []).append(handler)

    def unsubscribe(self, event_type: str, handler: Callable[[Event], None]) -> None:
        with self._lock:
            if handler in self._subs.get(event_type, []):
                self._subs[event_type].remove(handler)

    def publish(self, event: Event | str, payload: dict | None = None, source: str = "system") -> None:
        if isinstance(event, str):
            event = Event(event, payload or {}, source, time.time())
        if not event.ts:
            event.ts = time.time()
        self.published += 1
        with self._lock:
            handlers = list(self._subs.get(event.type, []))
            handlers += list(self._subs.get("*", []))
            self.history.append(event)
        for h in handlers:
            try:
                h(event)
            except Exception as exc:  # 事件处理器异常不得影响主流程
                try:
                    from .observability.logger_core import log
                    log.error("event handler failed", extra={"event": event.type, "err": repr(exc)})
                except Exception:
                    pass

    def recent(self, limit: int = 50, types: list[str] | None = None) -> list[dict]:
        with self._lock:
            items = list(self.history)
        if types:
            items = [e for e in items if e.type in types]
        return [
            {"type": e.type, "source": e.source, "ts": e.ts, "payload": e.payload}
            for e in items[-limit:][::-1]
        ]


bus = EventBus()
