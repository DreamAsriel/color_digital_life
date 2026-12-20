"""无重启热重载（AstrBot 同款体验）。"""
from __future__ import annotations

import threading
import time

from global_base.observability.logger_core import log

from .plugin_manager import manager


class HotReloader:
    def __init__(self, interval: float = 3.0):
        self.interval = interval
        self._thread: threading.Thread | None = None
        self._running = False

    def start(self) -> None:
        if self._running:
            return
        self._running = True
        self._thread = threading.Thread(target=self._loop, name="plugin-hot-reload", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._running = False

    def _loop(self) -> None:
        while self._running:
            try:
                reloaded = manager.hot_reload()
                if reloaded:
                    log.info("热重载完成", {"plugins": reloaded})
            except Exception as exc:
                log.error("热重载异常", {"err": repr(exc)[:160]})
            time.sleep(self.interval)


hot_reloader = HotReloader()
