"""用户虚拟货币：模型 token 自动结算金币，金币仅用于角色投喂。

汇率（每 10,000 token）：
- 饱食度 > 45：1 金币
- 15 <= 饱食度 <= 45（中度饥饿）：5 金币
- 饱食度 < 15（极度饥饿）：10 金币

状态持久化在 kv["wallet_state"]，避免新增数据库依赖。
"""
from __future__ import annotations

import threading
import time

from global_base.config import config
from global_base.database.base_db import db
from global_base.observability.logger_core import log

KV_KEY = "wallet_state"
_LOCK = threading.RLock()


def _defaults() -> dict:
    return {
        "balance": float(config.get("economy.initial_coins", 30.0)),
        "tokens_total": 0,
        "coins_earned": 0.0,
        "coins_spent": 0.0,
        "ledger": [],
        "updated_at": time.time(),
    }


def _state() -> dict:
    raw = db.get_kv(KV_KEY)
    if not isinstance(raw, dict):
        raw = {}
    data = _defaults()
    data.update(raw)
    if not isinstance(data.get("ledger"), list):
        data["ledger"] = []
    return data


def _save(data: dict) -> None:
    data["updated_at"] = time.time()
    data["ledger"] = (data.get("ledger") or [])[-80:]
    db.set_kv(KV_KEY, data)


def _satiety() -> float:
    try:
        from life_state_flow.energy_emotion_flow import life_state
        return float(life_state.snapshot().get("satiety", 85.0))
    except Exception:
        try:
            return max(0.0, min(110.0, 110.0 - float(config.get("life.hunger", 25.0))))
        except Exception:
            return 85.0


def exchange_rate() -> int:
    """返回每 10,000 token 对应的金币数。"""
    sat = _satiety()
    if sat < 15:
        return 10
    if sat <= 45:
        return 5
    return 1


def balance() -> float:
    with _LOCK:
        return round(float(_state().get("balance", 0.0)), 4)


def summary() -> dict:
    with _LOCK:
        data = _state()
        sat = _satiety()
        return {
            "balance": round(float(data.get("balance", 0.0)), 4),
            "tokens_total": int(data.get("tokens_total", 0)),
            "coins_earned": round(float(data.get("coins_earned", 0.0)), 4),
            "coins_spent": round(float(data.get("coins_spent", 0.0)), 4),
            "rate_per_10k": exchange_rate(),
            "satiety": round(sat, 1),
            "ledger": data.get("ledger", [])[-20:],
            "updated_at": data.get("updated_at", 0),
        }


def record_tokens(tokens: int, kind: str = "", model: str = "") -> dict:
    """模型调用结束后结算金币。tokens 为本次实际总 token 数。"""
    try:
        tokens = max(0, int(tokens or 0))
    except Exception:
        tokens = 0
    if tokens <= 0:
        return summary()
    with _LOCK:
        data = _state()
        rate = exchange_rate()
        coins = tokens / 10000.0 * rate
        data["tokens_total"] = int(data.get("tokens_total", 0)) + tokens
        data["coins_earned"] = float(data.get("coins_earned", 0.0)) + coins
        data["balance"] = float(data.get("balance", 0.0)) + coins
        data["ledger"].append({
            "at": time.time(), "type": "model_usage", "tokens": tokens,
            "rate": rate, "amount": round(coins, 4), "kind": kind, "model": model,
        })
        _save(data)
    return summary()


def spend(amount: float, reason: str = "消费") -> tuple[bool, dict]:
    amount = round(max(0.0, float(amount or 0)), 4)
    with _LOCK:
        data = _state()
        bal = float(data.get("balance", 0.0))
        if amount > bal + 1e-9:
            return False, {"balance": round(bal, 4), "need": amount, "short": round(amount - bal, 4)}
        data["balance"] = round(bal - amount, 4)
        data["coins_spent"] = float(data.get("coins_spent", 0.0)) + amount
        data["ledger"].append({
            "at": time.time(), "type": "spend", "amount": -amount, "reason": reason,
        })
        _save(data)
    return True, {"balance": round(float(data["balance"]), 4)}


def grant(amount: float, reason: str = "奖励") -> dict:
    amount = round(max(0.0, float(amount or 0)), 4)
    with _LOCK:
        data = _state()
        data["balance"] = round(float(data.get("balance", 0.0)) + amount, 4)
        data["coins_earned"] = float(data.get("coins_earned", 0.0)) + amount
        data["ledger"].append({
            "at": time.time(), "type": "grant", "amount": amount, "reason": reason,
        })
        _save(data)
    return summary()


def reset(balance_value: float | None = None) -> dict:
    with _LOCK:
        data = _state()
        if balance_value is not None:
            data["balance"] = max(0.0, float(balance_value))
        data["ledger"].append({"at": time.time(), "type": "reset", "amount": data["balance"]})
        _save(data)
    return summary()


def install() -> None:
    """幂等安装（当前通过 llm_client 直接调用，预留钩子式扩展）。"""
    return None


__all__ = [
    "balance", "summary", "record_tokens", "spend", "grant", "reset",
    "exchange_rate", "install",
]
