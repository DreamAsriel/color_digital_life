"""指标统计：模型调用量、token、延迟、运行时长。"""
from __future__ import annotations

import threading
import time
from collections import deque


class TraceMetrics:
    def __init__(self):
        self.started_at = time.time()
        self._lock = threading.RLock()
        self.by_model: dict[str, dict] = {}
        self.total_tokens = 0
        self.total_calls = 0
        self.failures = 0
        self.latency: deque = deque(maxlen=200)
        self.hourly: deque = deque(maxlen=288)  # 5 分钟粒度
        self._last_bucket = 0

    def record(self, model_id: str, name: str, kind: str = "chat", tokens: int = 0,
               latency: float = 0.0, ok: bool = True) -> None:
        with self._lock:
            m = self.by_model.setdefault(model_id or "local", {
                "id": model_id or "local", "name": name or "本地模拟大脑", "kind": kind,
                "calls": 0, "tokens": 0, "fail": 0, "latency": 0.0,
            })
            m["calls"] += 1
            m["tokens"] += int(tokens or 0)
            m["latency"] = round((m["latency"] * 0.8) + latency * 0.2, 3)
            if not ok:
                m["fail"] += 1
                self.failures += 1
            self.total_calls += 1
            self.total_tokens += int(tokens or 0)
            if latency:
                self.latency.append(latency)
            self._bucket(int(tokens or 0))

    def _bucket(self, tokens: int) -> None:
        bucket = int(time.time() // 300) * 300
        if not self.hourly or self.hourly[-1]["t"] != bucket:
            self.hourly.append({"t": bucket, "calls": 1, "tokens": tokens})
        else:
            self.hourly[-1]["calls"] += 1
            self.hourly[-1]["tokens"] += tokens

    @property
    def uptime(self) -> float:
        return time.time() - self.started_at

    def snapshot(self) -> dict:
        with self._lock:
            models = sorted(self.by_model.values(), key=lambda x: x["calls"], reverse=True)
            return {
                "uptime": round(self.uptime, 1),
                "total_calls": self.total_calls,
                "total_tokens": self.total_tokens,
                "failures": self.failures,
                "avg_latency": round(sum(self.latency) / len(self.latency), 3) if self.latency else 0,
                "models": models,
                "hourly": list(self.hourly)[-72:],
            }


metrics = TraceMetrics()
