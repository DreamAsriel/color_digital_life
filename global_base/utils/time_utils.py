"""时间、生物钟与离线时长推演工具。"""
from __future__ import annotations

import datetime as _dt
import time

FMT = "%Y-%m-%d %H:%M:%S"


def now() -> _dt.datetime:
    return _dt.datetime.now()


def now_str() -> str:
    return now().strftime(FMT)


def ts() -> float:
    return time.time()


def today() -> str:
    return now().strftime("%Y-%m-%d")


def parse(text: str, default=None) -> _dt.datetime:
    for fmt in (FMT, "%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d"):
        try:
            return _dt.datetime.strptime(text, fmt)
        except (ValueError, TypeError):
            continue
    return default


def parse_hm(text: str, default=(7, 0)):
    try:
        h, m = str(text).strip().split(":")
        return int(h) % 24, int(m) % 60
    except Exception:
        return default


def at_hm(day: _dt.date, hm: tuple[int, int]) -> _dt.datetime:
    return _dt.datetime(day.year, day.month, day.day, hm[0], hm[1])


def humanize_seconds(sec: float) -> str:
    sec = int(max(0, sec))
    if sec < 60:
        return f"{sec} 秒"
    if sec < 3600:
        return f"{sec // 60} 分钟"
    if sec < 86400:
        return f"{sec // 3600} 小时 {sec % 3600 // 60} 分钟"
    return f"{sec // 86400} 天 {sec % 86400 // 3600} 小时"


def in_window(hour: int, start: int, end: int) -> bool:
    """支持跨零点的窗口，例如 20 -> 5。"""
    if start == end:
        return True
    if start < end:
        return start <= hour < end
    return hour >= start or hour < end


def activity_level(hour: int) -> str:
    if 0 <= hour < 6:
        return "low"
    if hour < 9:
        return "mid"
    if hour < 12:
        return "high"
    if hour < 14:
        return "mid"
    if hour < 18:
        return "high"
    if hour < 22:
        return "mid"
    return "low"


def sleep_recover(hours: float, rate: float = 20.0) -> float:
    """睡眠恢复：饱和曲线，8 小时约恢复 60 个百分点（30% -> 90%）。"""
    import math
    if hours <= 0:
        return 0.0
    return 62.0 * (1.0 - math.exp(-hours / 2.5))


def nap_recover(minutes: float) -> float:
    """小睡恢复：30min~2h，递增对数函数。"""
    import math
    m = max(0.0, min(120.0, minutes))
    if m <= 0:
        return 0.0
    return 8.0 + 22.0 * math.log1p(m / 30.0) / math.log(5.0)
