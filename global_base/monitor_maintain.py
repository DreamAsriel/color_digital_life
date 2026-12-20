"""进程监测：CPU / 内存 / GPU、日志采集、系统健康。"""
from __future__ import annotations

import ctypes
import shutil
import threading
import time
from collections import deque
from ctypes import wintypes

from global_base.config import config


class _MEMORYSTATUSEX(ctypes.Structure):
    _fields_ = [
        ("dwLength", wintypes.DWORD), ("dwMemoryLoad", wintypes.DWORD),
        ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
        ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
        ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
        ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
    ]


class _FILETIME(ctypes.Structure):
    _fields_ = [("dwLowDateTime", wintypes.DWORD), ("dwHighDateTime", wintypes.DWORD)]


def _ft_to_int(ft: _FILETIME) -> int:
    return (ft.dwHighDateTime << 32) | ft.dwLowDateTime


class Monitor:
    def __init__(self):
        self.history: deque = deque(maxlen=max(60, int(config.get("monitor.history_minutes", 120)) * 20))
        self._lock = threading.RLock()
        self._last_times = None
        self._gpu_name = ""
        self._gpu_checked = False

    def memory(self) -> dict:
        try:
            stat = _MEMORYSTATUSEX()
            stat.dwLength = ctypes.sizeof(_MEMORYSTATUSEX)
            if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat)):
                raise OSError("GlobalMemoryStatusEx failed")
            total = stat.ullTotalPhys / 1024 ** 3
            used = (stat.ullTotalPhys - stat.ullAvailPhys) / 1024 ** 3
            return {"percent": round(stat.dwMemoryLoad, 1), "used": round(used, 1), "total": round(total, 1)}
        except Exception:
            return {"percent": 0, "used": 0, "total": 0}

    def cpu(self) -> float:
        try:
            idle, kern, user = _FILETIME(), _FILETIME(), _FILETIME()
            if not ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(idle), ctypes.byref(kern), ctypes.byref(user)):
                return 0.0
            now = (_ft_to_int(idle), _ft_to_int(kern), _ft_to_int(user))
            if self._last_times is None:
                self._last_times = now
                return 0.0
            d_idle = now[0] - self._last_times[0]
            d_total = (now[1] - self._last_times[1]) + (now[2] - self._last_times[2])
            self._last_times = now
            if d_total <= 0:
                return 0.0
            return round(max(0.0, min(100.0, (1 - d_idle / d_total) * 100)), 1)
        except Exception:
            return 0.0

    def gpu(self) -> dict:
        if not self._gpu_checked:
            self._gpu_checked = True
            try:
                import subprocess
                out = subprocess.run(["nvidia-smi", "--query-gpu=name,utilization.gpu", "--format=csv,noheader"],
                                     capture_output=True, text=True, timeout=3)
                if out.returncode == 0 and out.stdout.strip():
                    name, util = out.stdout.strip().splitlines()[0].split(",")
                    self._gpu_name = name.strip()
                    return {"percent": float(util.strip().rstrip("%")), "name": self._gpu_name}
            except Exception:
                pass
        return {"percent": None, "name": self._gpu_name}

    def disk(self) -> dict:
        try:
            usage = shutil.disk_usage("C:\\")
            return {"free": round(usage.free / 1024 ** 3, 1), "total": round(usage.total / 1024 ** 3, 1)}
        except Exception:
            return {"free": 0, "total": 0}

    def sample(self) -> dict:
        mem = self.memory()
        gpu = self.gpu()
        item = {"t": time.time(), "cpu": self.cpu(), "mem": mem["percent"], "mem_used": mem["used"],
                "mem_total": mem["total"], "gpu": gpu["percent"], "gpu_name": gpu["name"],
                "disk_free": self.disk()["free"]}
        with self._lock:
            self.history.append(item)
        return item

    def latest(self) -> dict:
        with self._lock:
            return self.history[-1] if self.history else self.sample()

    def series(self, limit: int = 120) -> list[dict]:
        with self._lock:
            return list(self.history)[-limit:]


monitor = Monitor()
