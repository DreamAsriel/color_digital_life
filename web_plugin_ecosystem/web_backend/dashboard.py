"""首页总览：硬件监控、模型调用、运行统计。"""
from __future__ import annotations

import time

from global_base.config import config
from global_base.monitor_maintain import monitor
from global_base.observability.trace_metrics import metrics
from global_base.utils import time_utils
from global_base.utils.life_cycle_tick import lifecycle
from life_state_flow.energy_emotion_flow import life_state


def overview() -> dict:
    sysinfo = monitor.latest()
    state = life_state.snapshot()
    return {
        "system": {
            "cpu": sysinfo.get("cpu", 0),
            "mem": sysinfo.get("mem", 0),
            "mem_used": sysinfo.get("mem_used", 0),
            "mem_total": sysinfo.get("mem_total", 0),
            "gpu": sysinfo.get("gpu"),
            "gpu_name": sysinfo.get("gpu_name", ""),
            "disk_free": sysinfo.get("disk_free", 0),
        },
        "metrics": metrics.snapshot(),
        "state": {"energy": state["energy"], "hunger": state["hunger"],
                  "emotion": state["emotion"], "emotion_color": state["emotion_color"],
                  "sleeping": state["sleeping"], "valence": state["valence"]},
        "lifecycle": lifecycle.status(),
        "version": config.get("project.version", "1.0.0"),
        "server_time": time_utils.now_str(),
    }


def history(minutes: int = 120) -> dict:
    points = monitor.series(limit=max(10, minutes * 2))
    return {"ok": True, "system": points, "hourly": metrics.snapshot()["hourly"]}


def register(api):
    api.add("GET", "/api/overview", lambda body, query: {"ok": True, **overview()})
    api.add("GET", "/api/metrics/history", lambda body, query: history(int(query.get("minutes", 120))))
    api.add("GET", "/api/health", lambda body, query: {"ok": True, "ts": time.time()})
