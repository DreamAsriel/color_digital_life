"""按真实本地时间自动轮转虚拟环境。

规则（与家.html 主环境共用系统时间）：
- 关闭轮转：强制留在 home（家）。
- 学校：周一至周五 07:00 <= 本地时间 < 17:30；17:30 回主环境。
- 商场：周六、周日 10:00 <= 本地时间 < 20:00；精力 >= 70，
  主环境没有待办、没有正在进行的进程、且没有在聊天时进入；
  进入后停留随机 30~120 分钟，到点回主环境。
  回到主环境后如果条件仍满足，可以再次进入（每次重新随机 30~120 分钟）。
"""
from __future__ import annotations

import datetime as dt
import random
import threading
import time

from global_base.config import config
from global_base.database.base_db import db
from global_base.observability.logger_core import log
from global_base.utils import time_utils

_LOCK = threading.RLock()
KV_KEY = "env_rotation_state"
TODOS_COLLECTION = "todos"
PROCESS_COLLECTION = "processes"
ACTIVE_TODO = {"pending", "todo", "open", "in_progress", "doing", "running"}
ACTIVE_PROCESS = {"running", "active", "queued", "in_progress", "doing", "pending"}
MALL_DURATION_RANGE_MIN = (30, 120)


def enabled() -> bool:
    cfg = config.get("env", {}) or {}
    if "rotation_enabled" in cfg:
        return bool(cfg.get("rotation_enabled"))
    try:
        cfg_file = config.get("env_rotation.enabled", False)
        return bool(cfg_file)
    except Exception:
        return False


def _state() -> dict:
    raw = db.get_kv(KV_KEY) or {}
    return {
        "scene": raw.get("scene"),
        "active_since": raw.get("active_since"),
        "mall_until": raw.get("mall_until"),
        "mall_entered_at": raw.get("mall_entered_at"),
        "last_switch_at": raw.get("last_switch_at"),
        "last_reason": raw.get("last_reason", ""),
        "last_rule": raw.get("last_rule", ""),
        "last_blockers": raw.get("last_blockers", []),
        "last_energy": raw.get("last_energy"),
        "history": list(raw.get("history") or [])[-30:],
    }


def _save(state: dict) -> None:
    db.set_kv(KV_KEY, state)


def _life_state() -> dict:
    try:
        from life_state_flow.energy_emotion_flow import life_state
        return life_state.snapshot()
    except Exception:
        return {}


def _env_scene() -> str:
    try:
        from life_state_flow.virtual_env import env_sim
        return (env_sim.config_state().get("scene") or "home")
    except Exception:
        return "home"


def _switch(target: str, reason: str, rule: str, state: dict) -> None:
    from life_state_flow.virtual_env import env_sim
    old = _env_scene()
    if old == "school" and target == "home" and rule == "school_close":
        try:
            from life_state_flow.energy_emotion_flow import life_state
            life_state.settle_school_day()
        except Exception as exc:
            log.warn("学校放学饱食结算失败", {"error": str(exc)})
    env_sim.set_scene(target)
    now = time.time()
    state["scene"] = target
    state["active_since"] = now
    state["last_switch_at"] = now
    state["last_reason"] = reason
    state["last_rule"] = rule
    state["history"].append({"at": now, "from": old, "to": target, "reason": reason, "rule": rule})
    state["history"] = state["history"][-30:]
    log.info("环境轮转切换", {"from": old, "to": target, "rule": rule, "reason": reason})


def _active_todos() -> list[dict]:
    try:
        rows = db.col(TODOS_COLLECTION).all()
    except Exception:
        rows = []
    out = []
    for row in rows:
        status = str(row.get("status", "pending")).lower()
        if status in ACTIVE_TODO and not row.get("done") and not row.get("completed"):
            out.append(row)
    return out


def _active_processes() -> list[dict]:
    try:
        rows = db.col(PROCESS_COLLECTION).all()
    except Exception:
        rows = []
    out = []
    for row in rows:
        status = str(row.get("status", "running")).lower()
        if status in ACTIVE_PROCESS and not row.get("done") and not row.get("finished"):
            out.append(row)
    return out


def _chat_active(now: float) -> bool:
    try:
        presence = db.get_kv("chat_presence") or {}
        if now < float(presence.get("chat_active_until") or 0):
            return True
        if now - float(presence.get("last_chat_at") or 0) < 60:
            return True
    except Exception:
        pass
    try:
        for row in reversed(db.col("conversations").all()[-20:]):
            if now - float(row.get("at") or 0) < 60:
                return True
    except Exception:
        pass
    return False


def _school_window(now_dt: dt.datetime) -> bool:
    return now_dt.weekday() < 5 and (7, 0) <= (now_dt.hour, now_dt.minute) < (17, 30)


def _mall_window(now_dt: dt.datetime) -> bool:
    return now_dt.weekday() >= 5 and (10, 0) <= (now_dt.hour, now_dt.minute) < (20, 0)


def _yesterday_midnight(now_dt: dt.datetime) -> dt.datetime:
    return now_dt.replace(hour=0, minute=0, second=0, microsecond=0)


def _mall_eligibility(now: float, now_dt: dt.datetime | None = None) -> dict:
    # 使用调用方传入的时刻判定窗口，保证 tick(now) 与 status(now) 的
    # 结果完全由同一个时间点决定（测试可注入时间，不受真实时钟影响）。
    now_dt = now_dt or dt.datetime.fromtimestamp(now)
    life = _life_state()
    energy = float(life.get("energy", 0) or 0)
    todos = _active_todos()
    processes = _active_processes()
    chatting = _chat_active(now)
    blockers = []
    if not _mall_window(now_dt):
        blockers.append("不在周末 10:00-20:00")
    if energy < 70:
        blockers.append(f"精力 {energy:.1f} < 70")
    if todos:
        blockers.append(f"主环境有 {len(todos)} 条待办")
    if processes:
        blockers.append(f"主环境有 {len(processes)} 个进行中的进程")
    if chatting:
        blockers.append("正在与用户聊天")
    return {"eligible": not blockers, "blockers": blockers, "energy": energy,
            "todos": len(todos), "processes": len(processes), "chatting": chatting,
            "mall_window": _mall_window(now_dt)}


def _next_hint(now_dt: dt.datetime, window_start: tuple[int, int], window_end: tuple[int, int]) -> float:
    h, m = window_start
    target = now_dt.replace(hour=h, minute=m, second=0, microsecond=0)
    if now_dt >= target:
        target += dt.timedelta(days=1)
    return target.timestamp()


def status(now: float | None = None) -> dict:
    now = time.time() if now is None else now
    now_dt = time_utils.now() if now is None else dt.datetime.fromtimestamp(now)
    state = _state()
    life = _life_state()
    mall = _mall_eligibility(now, now_dt)
    scene = _env_scene()
    next_action = None
    if not enabled():
        hint = "轮转未开启，保持主环境（家）"
    elif scene == "school":
        hint = "学校时段结束后自动返回家"
    elif scene == "mall":
        hint = "商场停留时间结束后自动返回家"
    elif _school_window(now_dt):
        hint = "学校时段已开启"
    elif _mall_window(now_dt):
        hint = "周末商场时段，满足条件时自动前往商场"
    else:
        hint = "当前保持主环境（家）"
    return {
        "enabled": enabled(),
        "scene": scene,
        "rule_enabled": enabled(),
        "active_since": state.get("active_since"),
        "last_switch_at": state.get("last_switch_at"),
        "last_reason": state.get("last_reason", ""),
        "last_rule": state.get("last_rule", ""),
        "last_blockers": state.get("last_blockers", []),
        "mall_until": state.get("mall_until") if scene == "mall" else None,
        "energy": round(float(life.get("energy", 0) or 0), 1),
        "eligible": mall["eligible"],
        "blockers": mall["blockers"],
        "todos": mall["todos"],
        "processes": mall["processes"],
        "chatting": mall["chatting"],
        "mall_window": mall["mall_window"],
        "school_window": _school_window(now_dt),
        "hint": hint,
        "local_time": now_dt.strftime("%Y-%m-%d %H:%M:%S"),
        "history": state.get("history", [])[-10:],
    }


def _finish_mall_visit(state: dict) -> None:
    state["mall_until"] = None
    state["mall_entered_at"] = None


def tick(now: float | None = None, roll: float | None = None) -> dict:
    """由生命心跳每分钟调用。变更只发生在条件跨界时。"""
    with _LOCK:
        now = time.time() if now is None else float(now)
        now_dt = dt.datetime.fromtimestamp(now)
        state = _state()
        enabled_now = enabled()
        scene = _env_scene()
        state["last_energy"] = round(float(_life_state().get("energy", 0) or 0), 1)

        if not enabled_now:
            if scene != "home":
                _switch("home", "环境轮转已关闭", "rotation_off", state)
            _save(state)
            return status(now)

        # 1) 商场停留到点 / 到营业结束 / 轮转期间强制校时。
        if scene == "mall":
            mall_until = float(state.get("mall_until") or 0)
            close_dt = now_dt.replace(hour=20, minute=0, second=0, microsecond=0)
            close_ts = close_dt.timestamp() if _mall_window(now_dt) else 0
            stop_ts = min(x for x in (mall_until, close_ts or mall_until) if x) if (mall_until or close_ts) else 0
            if stop_ts and now >= stop_ts:
                _finish_mall_visit(state)
                _switch("home", "商场停留结束", "mall_timeout", state)
                _save(state)
                return status(now)
            if not _mall_window(now_dt):
                _finish_mall_visit(state)
                _switch("home", "商场营业时段结束", "mall_closed", state)
                _save(state)
                return status(now)
            _save(state)
            return status(now)

        # 2) 学校时段优先。
        if _school_window(now_dt):
            if scene != "school":
                state["mall_until"] = None
                _switch("school", "工作日 07:00 学校时段", "school_open", state)
                _save(state)
                return status(now)
            _save(state)
            return status(now)
        if scene == "school":
            _switch("home", "学校 17:30 放学", "school_close", state)
            _save(state)
            return status(now)

        # 3) 周末商场自动进入。
        if scene != "home":
            _switch("home", "非轮转时段，回主环境", "fallback_home", state)
            _save(state)
            return status(now)
        elig = _mall_eligibility(now, now_dt)
        state["last_blockers"] = elig["blockers"]
        if elig["eligible"]:
            low, high = MALL_DURATION_RANGE_MIN
            minutes = int(roll if roll is not None else random.uniform(low, high))
            minutes = max(low, min(high, minutes))
            state["mall_until"] = now + minutes * 60
            state["mall_entered_at"] = now
            _switch("mall", f"周末商场条件满足，停留 {minutes} 分钟", "mall_enter", state)
        _save(state)
        return status(now)


def set_enabled(value: bool) -> dict:
    """开关环境轮转并立即生效（关闭立即回家）。"""
    with _LOCK:
        try:
            from life_state_flow.virtual_env import env_sim
            env_sim.save_config({"rotation_enabled": bool(value)})
        except Exception:
            pass
        config.set("env.rotation_enabled", bool(value))
        if not value:
            state = _state()
            if _env_scene() != "home":
                _switch("home", "环境轮转已关闭", "rotation_off", state)
            _save(state)
        return tick()


def install() -> None:
    try:
        from global_base.lifecycle_hooks import hooks
        hooks.register("on_tick", _on_tick_hook, priority=40, source="env_rotation")
    except Exception:
        pass


def _on_tick_hook(event) -> None:
    # 每轮心跳只做惰性检查；真正的自动判定由 life_cycle_tick 的 60 秒节拍调用。
    return None


__all__ = ["tick", "status", "set_enabled", "install", "enabled"]
