"""离线时长推演：同时结算夜间睡眠恢复与白天清醒消耗。

规则来自《精力、情绪开发方案》：
- 小于忽略阈值忽略；
- 离开时正在睡：继续睡到原定起床时间，不强制清醒；
- 超过离线忽略阈值：按昼夜节律切段，夜间睡眠和白天清醒都要计算；
- 心情/情绪慢速回归，保留醒来时的余感；
- 体力/心力双轨与睡眠债一起推演。
"""
from __future__ import annotations

import datetime as dt
import math

from global_base.config import config
from global_base.utils import time_utils

from ..bio_clock_sleep import schedule
from ..hunger_state import gain as hunger_gain


def _track(snapshot: dict, key: str, fallback: float) -> float:
    try:
        return max(0.0, min(120.0, float(snapshot.get(key, fallback))))
    except (TypeError, ValueError):
        return fallback


def simulate(snapshot: dict, offline_seconds: float) -> dict:
    ignore_min = float(config.get("life.offline.ignore_minutes", 10))
    offline_seconds = max(0.0, float(offline_seconds))
    hours = offline_seconds / 3600.0
    energy = _track(snapshot, "energy", 80.0)
    physical = _track(snapshot, "physical_energy", energy)
    mental = _track(snapshot, "mental_energy", energy)
    cap = max(100.0, float(config.get("life.energy_cap", 120.0)))
    debt = max(0.0, min(4.0, float(snapshot.get("sleep_debt", 0.0) or 0.0)))
    valence = float(snapshot.get("valence", 0.18))
    arousal = float(snapshot.get("arousal", 0.32))
    mood_valence = float(snapshot.get("mood_valence", valence))
    mood_arousal = float(snapshot.get("mood_arousal", arousal))
    result = {
        "ignored": offline_seconds < ignore_min * 60,
        "hours": round(hours, 2),
        "energy": energy,
        "physical_energy": physical,
        "mental_energy": mental,
        "sleep_debt": debt,
        "sleeping": bool(snapshot.get("sleeping")),
        "sleep_until": float(snapshot.get("sleep_until") or 0.0),
        "sleep_kind": str(snapshot.get("sleep_kind") or ""),
        "hunger": float(snapshot.get("hunger", 25)),
        "valence": valence,
        "arousal": arousal,
        "mood_valence": mood_valence,
        "mood_arousal": mood_arousal,
        "summary": "",
        "night_hours": 0.0,
        "awake_hours": 0.0,
    }
    if result["ignored"]:
        result["summary"] = "停机时间很短，忽略不计。"
        return result

    now = time_utils.now()
    started = now - dt.timedelta(seconds=offline_seconds)
    sleep_until = float(snapshot.get("sleep_until") or 0.0)
    cursor = started
    if result["sleeping"] and sleep_until > started.timestamp():
        # 继续睡到原定起床时间；若离线结束时仍没到点，保持睡眠状态。
        end_ts = min(now.timestamp(), sleep_until)
        result["night_hours"] += max(0.0, end_ts - started.timestamp()) / 3600.0
        cursor = dt.datetime.fromtimestamp(end_ts, tz=started.tzinfo)
        if sleep_until > now.timestamp():
            result["sleeping"] = True
            result["sleep_until"] = sleep_until
        else:
            result["sleeping"] = False
            result["sleep_until"] = 0.0
    else:
        result["sleeping"] = False
        result["sleep_until"] = 0.0

    # 剩下的清醒时间按昼夜节律切开：夜间段按睡眠恢复，白天段按清醒消耗。
    step = dt.timedelta(minutes=10)
    while cursor < now:
        nxt = min(now, cursor + step)
        seg_h = (nxt - cursor).total_seconds() / 3600.0
        if schedule.is_night(cursor.hour):
            result["night_hours"] += seg_h
            # 醒来后到了夜间又睡着，离线结束时不再显示人工“未醒”状态。
            result["sleeping"] = False
        else:
            result["awake_hours"] += seg_h
        cursor = nxt

    night_hours = result["night_hours"]
    awake_hours = result["awake_hours"]

    # 夜间恢复：前快后慢的非线性曲线（约 4.5h 半衰期），从低精力睡 8h 可到 90~110。
    if night_hours > 0 and config.get("life.offline.simulate_sleep", True):
        recover_ratio = 1.0 - math.exp(-night_hours / 4.5)
        physical += (cap - physical) * recover_ratio
        mental += (cap - mental) * recover_ratio * 0.85
        if snapshot.get("sleeping") and not result["sleeping"] and snapshot.get("sleep_kind") == "night":
            # 已到原定起床时间；7.5 小时以下形成睡眠债，正常睡眠缓慢偿还。
            slept = night_hours
            if slept < 7.5:
                debt = min(4.0, debt + (7.5 - slept) * 0.8)
            else:
                debt = max(0.0, debt - min(1.0, (slept - 7.5) * 0.2 + 0.2))
        else:
            debt = max(0.0, debt - min(1.0, night_hours / 8.0))

    if awake_hours > 0:
        decay = float(config.get("life.energy_decay_per_hour", 4.2)) * awake_hours
        physical = max(2.0, physical - decay * 0.6)
        mental = max(2.0, mental - decay * 0.4)

    effective_cap = max(20.0, cap - min(4.0, debt) * 2.5)
    physical = max(2.0, min(effective_cap, physical))
    mental = max(2.0, min(effective_cap, mental))
    result["physical_energy"] = physical
    result["mental_energy"] = mental
    result["energy"] = max(2.0, min(effective_cap, physical * 0.5 + mental * 0.5))
    result["sleep_debt"] = debt

    result["hunger"] = min(100.0, result["hunger"] + hunger_gain(awake_hours + night_hours, result["energy"]))
    # 情绪/心情慢速回归，越快越接近底色，但保留一点原状态。
    k = 1.0 - math.pow(0.5, hours / 6.0)
    baseline_v = float(config.get("life.emotion_baseline_valence", 0.18))
    result["mood_valence"] = mood_valence + (baseline_v - mood_valence) * k
    result["mood_arousal"] = mood_arousal + (0.32 - mood_arousal) * k
    result["valence"] = valence + (result["mood_valence"] - valence) * k
    result["arousal"] = arousal + (result["mood_arousal"] - arousal) * k

    parts = []
    if night_hours > 0:
        parts.append(f"其中约 {night_hours:.1f} 小时处于睡眠/夜间，已按非线性恢复结算")
    if awake_hours > 0:
        parts.append(f"约 {awake_hours:.1f} 小时清醒，已按昼夜活动系数消耗")
    if debt > 0.05:
        parts.append(f"睡眠债 {debt:.1f} 小时，精力上限临时降到 {effective_cap:.0f}")
    result["summary"] = (f"离线 {time_utils.humanize_seconds(offline_seconds)}，"
                         + "，".join(parts) + f"。精力 {result['energy']:.0f}%，"
                         f"体力 {physical:.0f}/心力 {mental:.0f}。")
    if result["sleeping"]:
        result["summary"] += f"，仍在睡，预计 {time.strftime('%H:%M', time.localtime(result['sleep_until']))} 醒来。"
    if result["hunger"] > 80:
        result["summary"] += "，醒来时有点饿。"
    if result["energy"] < 25:
        result["summary"] += "，看起来还是很没精神。"
    return result
