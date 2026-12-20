"""饥饿值状态机：饱食度上限 110、五档感知、学校/商场规则与食物价格。

对外兼容旧接口：`hunger` 仍表示“饥饿缺口”（0=最饱，110=最饿），
`饱食度 E = 110 - hunger`。旧代码里的 100 上限已统一迁移为 110。
"""
from __future__ import annotations

import datetime as dt
import random

from global_base.config import config

MAX_SATIETY = 110.0

# 兼容旧接口：名称 -> 饱食度回复值
FOODS = {
    "面包": 12, "饭团": 18, "拉面": 30, "火锅": 45, "蛋糕": 15, "咖啡": 5,
    "水果": 10, "牛奶": 8, "零食": 6, "家常菜": 35,
}

FOOD_META = {
    "面包": {"price": 2, "kind": "主食", "desc": "简单顶饿"},
    "饭团": {"price": 3, "kind": "主食", "desc": "方便携带"},
    "拉面": {"price": 6, "kind": "主食", "desc": "热腾腾的一碗"},
    "火锅": {"price": 12, "kind": "大餐", "desc": "吃得很满足"},
    "蛋糕": {"price": 4, "kind": "甜点", "desc": "甜甜的，心情也会变好"},
    "咖啡": {"price": 2, "kind": "饮品", "desc": "提神但不太顶饿"},
    "水果": {"price": 3, "kind": "零食", "desc": "清爽健康"},
    "牛奶": {"price": 2, "kind": "饮品", "desc": "温和暖胃"},
    "零食": {"price": 1, "kind": "零食", "desc": "便宜解馋"},
    "家常菜": {"price": 8, "kind": "正餐", "desc": "像家里做的一样"},
}

STAGES = [
    {"id": "overfull", "name": "过饱", "min": 100, "max": 110, "desc": "腹部强烈饱胀，行动权重降低，饱到不想动"},
    {"id": "full", "name": "饱腹", "min": 75, "max": 100, "desc": "没有饥饿或过饱的负反馈，可自由探索"},
    {"id": "mild", "name": "轻度饥饿", "min": 45, "max": 75, "desc": "会想到让用户投喂，仍能兼顾原有任务"},
    {"id": "moderate", "name": "中度饥饿", "min": 15, "max": 45, "desc": "主动暂停非核心任务，把求投喂设为高优先级"},
    {"id": "starving", "name": "极度饥饿", "min": 0, "max": 15, "desc": "生存警戒，会自行用余额买食物并解释"},
]


def foods() -> list[dict]:
    out = []
    for name, value in FOODS.items():
        meta = FOOD_META.get(name, {"price": 2, "kind": "食物", "desc": ""})
        out.append({"name": name, "value": value, "price": meta["price"],
                    "kind": meta["kind"], "desc": meta["desc"]})
    return out


def price(food: str) -> int:
    return int(FOOD_META.get(food, {}).get("price", 2))


def value(food: str) -> int:
    return int(FOODS.get(food, 10))


def satiety(hunger: float) -> float:
    return max(0.0, min(MAX_SATIETY, MAX_SATIETY - float(hunger or 0.0)))


def hunger_from_satiety(value_e: float) -> float:
    return max(0.0, min(MAX_SATIETY, MAX_SATIETY - float(value_e or 0.0)))


def stage(satiety_value: float) -> dict:
    e = max(0.0, min(MAX_SATIETY, float(satiety_value or 0.0)))
    for item in STAGES:
        if item["min"] <= e < item["max"]:
            return dict(item)
    if e >= MAX_SATIETY:
        return dict(STAGES[0])
    return dict(STAGES[-1])


def can_feed(satiety_value: float) -> tuple[bool, str]:
    e = float(satiety_value or 0.0)
    if e >= 105:
        return False, "吃得太饱啦～"
    if e > 100:
        return True, "吃得太饱啦～"
    return True, ""


def gain(dt_hours: float, energy: float) -> float:
    """静默状态一天 +50（饥饿缺口），精力消耗越大增长越快。"""
    per_hour = float(config.get("life.hunger_gain_per_day", 50.0)) / 24.0
    factor = 1.0 + max(0.0, (80.0 - energy)) / 160.0
    return per_hour * dt_hours * factor


def feed(hunger: float, food: str) -> tuple[float, int]:
    gained = value(food)
    return hunger_from_satiety(min(MAX_SATIETY, satiety(hunger) + gained)), gained


def energy_hunger_cost(energy_spent: float, level: str = "low") -> float:
    """按行为能耗等级折算饱食度消耗（返回饥饿缺口增量）。

    low：聊天/自主思考 0.5/精力；medium：游戏/绘画/学习 2/精力；
    high：运动/复杂互动 1/精力。
    """
    ratios = {"low": 0.5, "medium": 2.0, "high": 1.0}
    ratio = ratios.get(level, 0.5)
    return max(0.0, float(energy_spent or 0.0)) * ratio


def school_deduction(last_feed_ts: float | None, settle_ts: float,
                     rng: random.Random | None = None) -> dict:
    """17:30 放学结算：按最近投喂时间分档，返回扣减的饱食度。"""
    rnd = rng or random
    settle = dt.datetime.fromtimestamp(settle_ts)
    if not last_feed_ts:
        lo, hi, bucket = 35, 45, "从未投喂/12:00 之前"
    else:
        fed = dt.datetime.fromtimestamp(last_feed_ts)
        same_day = fed.date() == settle.date()
        t = fed.time()
        if same_day and t >= dt.time(16, 0):
            lo, hi, bucket = 2, 10, "16:00-17:30"
        elif same_day and t >= dt.time(14, 30):
            lo, hi, bucket = 12, 20, "14:30-16:00"
        elif same_day and t >= dt.time(12, 0):
            lo, hi, bucket = 22, 30, "12:00-14:30"
        else:
            lo, hi, bucket = 35, 45, "12:00 之前"
    amount = rnd.uniform(lo, hi)
    return {"amount": round(amount, 2), "range": [lo, hi], "bucket": bucket,
            "deducted": True}


MALL_EVENT_EFFECTS = {
    # 高能耗：移动、试玩、逛展，每分钟额外消耗 0.3 饱食度
    "move": {"name": "在商场里移动", "kind": "high", "satiety_per_min": 0.3, "minutes": (10, 25)},
    "play": {"name": "试玩", "kind": "high", "satiety_per_min": 0.3, "minutes": (10, 25)},
    "exhibit": {"name": "逛展", "kind": "high", "satiety_per_min": 0.3, "minutes": (15, 35)},
    # 低能耗：看电影，每分钟 0.1
    "movie": {"name": "看电影", "kind": "low", "satiety_per_min": 0.1, "minutes": (60, 120)},
    # 恢复：立即恢复
    "meal": {"name": "吃饭", "kind": "recover", "gain": (30, 50)},
    "milk_tea": {"name": "喝奶茶", "kind": "recover", "gain": (10, 15)},
    "snack": {"name": "吃小吃", "kind": "recover", "gain": (10, 15)},
}


def auto_feed_choice(satiety_value: float, balance: float) -> dict | None:
    """极度饥饿时，用余额挑选一份买得起的食物（优先满足度/价格比）。"""
    if satiety_value >= 15 or balance <= 0:
        return None
    affordable = [c for c in foods() if c["price"] <= balance + 1e-9]
    if not affordable:
        return None
    affordable.sort(key=lambda c: (-(c["value"] / max(1, c["price"])), c["price"]))
    pick = affordable[0]
    return {"name": pick["name"], "price": pick["price"], "value": pick["value"]}


__all__ = [
    "MAX_SATIETY", "FOODS", "FOOD_META", "STAGES", "foods", "price", "value",
    "satiety", "hunger_from_satiety", "stage", "can_feed", "gain", "feed",
    "energy_hunger_cost", "school_deduction", "MALL_EVENT_EFFECTS", "auto_feed_choice",
]
