"""日志核心：控制台 + 滚动文件 + Web 实时日志缓冲。"""
from __future__ import annotations

import logging
import logging.handlers
import threading
import time
from collections import deque
from pathlib import Path

from ..utils import file_io

ROOT = file_io.ROOT
LOG_DIR = ROOT / "data" / "logs"


class _RingHandler(logging.Handler):
    """把日志同时写入内存环形缓冲，供 WebUI 实时查看。"""

    def __init__(self, buffer: deque, callback=None):
        super().__init__()
        self.buffer = buffer
        self.callback = callback

    def emit(self, record: logging.LogRecord) -> None:
        try:
            item = {
                "ts": record.created,
                "time": time.strftime("%H:%M:%S", time.localtime(record.created)),
                "level": record.levelname,
                "module": record.name,
                "msg": record.getMessage(),
            }
        except Exception:
            return
        self.buffer.append(item)
        if self.callback:
            try:
                self.callback(item)
            except Exception:
                pass


class LoggerCore:
    def __init__(self, name: str = "color", max_items: int = 3000):
        self.buffer: deque = deque(maxlen=max_items)
        self._listeners: list = []
        self._lock = threading.RLock()
        file_io.ensure_dir(LOG_DIR)
        self.logger = logging.getLogger("color_digital_life")
        self.logger.setLevel(logging.DEBUG)
        self.logger.propagate = False
        if not self.logger.handlers:
            fmt = logging.Formatter("%(asctime)s | %(levelname)-5s | %(name)s | %(message)s", "%Y-%m-%d %H:%M:%S")
            fh = logging.handlers.RotatingFileHandler(LOG_DIR / "system.log", maxBytes=2 * 1024 * 1024,
                                                      backupCount=5, encoding="utf-8")
            fh.setFormatter(fmt)
            fh.setLevel(logging.INFO)
            self.logger.addHandler(fh)
            ch = logging.StreamHandler()
            ch.setFormatter(fmt)
            ch.setLevel(logging.INFO)
            self.logger.addHandler(ch)
            rh = _RingHandler(self.buffer, self._notify)
            rh.setFormatter(fmt)
            rh.setLevel(logging.DEBUG)
            self.logger.addHandler(rh)

    def _notify(self, item: dict) -> None:
        with self._lock:
            listeners = list(self._listeners)
        for cb in listeners:
            try:
                cb(item)
            except Exception:
                pass

    def add_listener(self, cb) -> None:
        with self._lock:
            self._listeners.append(cb)

    def _write(self, level: int, msg: str, extra: dict | None, exc: bool = False, stack: bool = False):
        if extra:
            msg = msg + " | " + " ".join(f"{k}={v}" for k, v in extra.items())
        self.logger.log(level, msg, exc_info=exc, stack_info=stack)

    def debug(self, msg: str, extra: dict | None = None, **kw):
        self._write(logging.DEBUG, msg, extra)

    def info(self, msg: str, extra: dict | None = None, **kw):
        self._write(logging.INFO, msg, extra)

    def warning(self, msg: str, extra: dict | None = None, **kw):
        self._write(logging.WARNING, msg, extra)

    def error(self, msg: str, extra: dict | None = None, exc: bool = False, **kw):
        self._write(logging.ERROR, msg, extra, exc=exc)

    def exception(self, msg: str, extra: dict | None = None):
        self._write(logging.ERROR, msg, extra, exc=True, stack=True)

    def lines(self, level: str | None = None, q: str = "", limit: int = 300, offset: int = 0) -> list[dict]:
        with self._lock:
            items = list(self.buffer)
        if level and level.upper() != "ALL":
            items = [i for i in items if i["level"] == level.upper()]
        if q:
            ql = q.lower()
            items = [i for i in items if ql in i["msg"].lower() or ql in i["module"].lower()]
        items = items[::-1]
        return items[offset:offset + limit]

    def clear(self) -> None:
        with self._lock:
            self.buffer.clear()
        try:
            (LOG_DIR / "system.log").write_text("", encoding="utf-8")
        except OSError:
            pass


log = LoggerCore()
