"""外部环境、设备、数据信号采集（天气 API、系统传感器）。"""
from __future__ import annotations

import json
import time
import urllib.parse
import urllib.request

from global_base.config import config
from global_base.database.base_db import db
from global_base.event_bus import bus
from global_base.events import EV_EXTERNAL
from global_base.observability.logger_core import log
from global_base.utils import time_utils


def connections() -> list[dict]:
    ext = config.get("external", {}) or {}
    out = []
    meta = {
        "weather": ("和风天气", "获取实时天气，影响环境与情绪"),
        "sensor": ("系统传感器", "采集本机 CPU / 内存等环境信号"),
        "device": ("本地设备", "对接本地智能设备或串口数据"),
    }
    cached = db.get_kv("external_status") or {}
    for key, (name, desc) in meta.items():
        cfg = ext.get(key, {}) or {}
        status = cached.get(key, {})
        out.append({
            "key": key, "name": name, "desc": desc,
            "enabled": bool(cfg.get("enabled")),
            "status": status.get("status", "未启用" if not cfg.get("enabled") else "已启用"),
            "last": status.get("last", ""),
            "summary": status.get("summary", ""),
            "config": cfg,
        })
    return out


def save(key: str, patch: dict) -> dict:
    ext = config.data.setdefault("external", {})
    ext.setdefault(key, {}).update(patch or {})
    config.save()
    return connections()


def _set_status(key: str, status: str, summary: str) -> None:
    cached = db.get_kv("external_status") or {}
    cached[key] = {"status": status, "summary": summary, "last": time_utils.now_str()}
    db.set_kv("external_status", cached)


def fetch_weather() -> dict:
    cfg = config.get("external.weather", {}) or {}
    if not cfg.get("enabled") or not cfg.get("key"):
        return {"ok": False, "error": "未启用或未配置密钥"}
    params = urllib.parse.urlencode({"location": cfg.get("city", "101010100"), "key": cfg.get("key")})
    url = f"{cfg.get('api', '').rstrip('/')}?{params}" if cfg.get("api", "").endswith("now") else f"{cfg.get('api')}&{params}"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "color-digital-life/3.0"})
        with urllib.request.urlopen(req, timeout=12) as resp:
            data = json.loads(resp.read().decode("utf-8", "replace"))
        now = (data.get("now") or {})
        summary = f"{now.get('text', '')} {now.get('temp', '')}°C 湿度{now.get('humidity', '')}%"
        _set_status("weather", "正常", summary)
        bus.publish(EV_EXTERNAL, {"key": "weather", "summary": summary}, source="external")
        life_effect(now.get("text", ""))
        return {"ok": True, "summary": summary, "raw": now}
    except Exception as exc:
        _set_status("weather", "异常", str(exc)[:80])
        log.warning("天气获取失败", {"err": repr(exc)[:120]})
        return {"ok": False, "error": str(exc)[:200]}


def life_effect(weather_text: str) -> None:
    from life_state_flow.energy_emotion_flow import life_state
    from core_basic_capability.emotion_system import emotion_perceive
    if not weather_text:
        return
    if any(w in weather_text for w in ("雨", "阴", "雪", "雾")):
        life_state.shift_emotion(-0.03, -0.01, "weather")
    elif any(w in weather_text for w in ("晴", "多云")):
        life_state.shift_emotion(0.02, 0.01, "weather")


def poll_sensors() -> dict:
    import shutil
    data = {"disk_free_gb": round(shutil.disk_usage("C:\\").free / 1024 ** 3, 1)}
    _set_status("sensor", "正常", f"C 盘剩余 {data['disk_free_gb']} GB")
    return data


def test(key: str) -> dict:
    if key == "weather":
        return fetch_weather()
    if key == "sensor":
        poll_sensors()
        return {"ok": True, "summary": "本地传感器可用"}
    return {"ok": False, "error": "该连接需要自行提供接口"}
