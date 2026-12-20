"""主动创作：从记忆与当下状态整理绘画提示词，按配置在活跃时段主动作画。

链路：
  记忆检索（正向、高权重优先） -> 提示词整理 -> 图像模型/本地兜底生成
  -> 按情绪计算的分享概率 -> OneBot v11 发送图片。

调度由生命心跳每分钟调用 ``tick``；全部条件都满足且距上次创作超过
``creation.proactive_interval_minutes`` 才会触发，活动窗口为本地时间。
"""
from __future__ import annotations

import datetime as dt
import random
import re
import threading
import time

from global_base.config import config
from global_base.database.base_db import db
from global_base.observability.logger_core import log
from global_base.utils import time_utils
from core_basic_capability import interaction_complement

STATE_KEY = "art_proactive_state"
_LOCK = threading.RLock()


def _cfg() -> dict:
    return config.get("creation", {}) or {}


def _window(now: float | None = None) -> dict:
    cfg = _cfg()
    start = time_utils.parse_hm(cfg.get("active_start", "07:00"), (7, 0))
    end = time_utils.parse_hm(cfg.get("active_end", "23:30"), (23, 30))
    now_dt = dt.datetime.fromtimestamp(time.time() if now is None else float(now))
    cur = (now_dt.hour, now_dt.minute)
    if start == end:
        inside = True
    elif start < end:
        inside = start <= cur < end
    else:
        inside = cur >= start or cur < end
    return {"inside": inside, "start": f"{start[0]:02d}:{start[1]:02d}",
            "end": f"{end[0]:02d}:{end[1]:02d}"}


def _state() -> dict:
    raw = db.get_kv(STATE_KEY) or {}
    return {
        "last_at": raw.get("last_at"),
        "last_prompt": raw.get("last_prompt", ""),
        "last_art_id": raw.get("last_art_id"),
        "last_share": raw.get("last_share"),
        "last_error": raw.get("last_error", ""),
        "last_reason": raw.get("last_reason", ""),
        "last_probability": raw.get("last_probability"),
        "last_roll": raw.get("last_roll"),
        "last_memories": raw.get("last_memories") or [],
        "manual_runs": int(raw.get("manual_runs") or 0),
    }


def _save(state: dict) -> None:
    db.set_kv(STATE_KEY, state)


def _life() -> dict:
    try:
        from life_state_flow.energy_emotion_flow import life_state
        return life_state.snapshot()
    except Exception:
        return {}


def share_probability(life: dict | None = None) -> float:
    """情绪值越低分享概率越低：valence -1 -> min，+1 -> max。"""
    cfg = _cfg()
    life = life if life is not None else _life()
    lo = float(cfg.get("share_min_prob", 10) or 10)
    hi = float(cfg.get("share_max_prob", 90) or 90)
    lo, hi = max(0.0, min(100.0, lo)), max(0.0, min(100.0, hi))
    if lo > hi:
        lo, hi = hi, lo
    valence = max(-1.0, min(1.0, float(life.get("valence", 0.0) or 0.0)))
    return round(lo + (hi - lo) * ((valence + 1.0) / 2.0), 1)


def pick_memories(limit: int = 5, offset: int = 0) -> list[dict]:
    """按权重、正向情感和当前饱食度给记忆排序，优先正向高权重。"""
    rows = db.col("memories").all()
    life = _life()
    satiety = max(0.0, min(110.0, float(life.get("satiety", 60) or 0)))
    sat_factor = 0.75 + 0.25 * (satiety / 110.0)
    scored = []
    for row in rows:
        text = str(row.get("text") or "").strip()
        if not text:
            continue
        weight = float(row.get("weight", row.get("importance", 0.5)) or 0.5)
        weight = max(0.0, min(1.0, weight))
        valence = max(-1.0, min(1.0, float(row.get("valence", 0.0) or 0.0)))
        emotional = 0.65 + 0.35 * valence
        score = weight * sat_factor * emotional
        scored.append((score, row))
    scored.sort(key=lambda x: (x[0], float(x[1].get("created_at") or 0)), reverse=True)
    if scored:
        offset %= len(scored)
        scored = scored[offset:] + scored[:offset]
    out = []
    for score, row in scored[:max(1, limit)]:
        out.append({"id": row.get("id"), "text": str(row.get("text") or "")[:180],
                    "weight": round(float(row.get("weight", row.get("importance", 0.5)) or 0.0), 3),
                    "valence": round(float(row.get("valence", 0.0) or 0.0), 3),
                    "score": round(score, 4)})
    return out


def build_prompt(memories: list[dict] | None = None, life: dict | None = None) -> str:
    life = life if life is not None else _life()
    memories = memories if memories is not None else pick_memories()
    texts = [str(m.get("text") or "").strip() for m in memories if str(m.get("text") or "").strip()]
    if not texts:
        return ""
    fragments = "；".join(texts[:4])
    emotion = life.get("emotion") or "平静"
    energy = float(life.get("energy", 0) or 0)
    satiety = float(life.get("satiety", 0) or 0)
    mood = "轻松明亮" if float(life.get("valence", 0) or 0) >= 0 else "安静柔和"
    return (f"把一段真实记忆画成一幅有生活气息的画面：{fragments}。"
            f"此刻情绪是{emotion}，精力约{energy:.0f}%，饱食度约{satiety:.0f}/110，"
            f"画面氛围{mood}，色调与构图柔和自然，不要文字。")


def _conditions(now: float, ignore_interval: bool = False) -> tuple[bool, list[str], dict]:
    cfg = _cfg()
    life = _life()
    win = _window(now)
    state = _state()
    blockers = []
    if not cfg.get("enabled"):
        blockers.append("绘画功能未开启")
    if not cfg.get("active_creation"):
        blockers.append("主动创作开关未开启")
    ready, why = interaction_complement.is_ready()
    if not ready:
        blockers.append(why)
    if not win["inside"]:
        blockers.append(f"不在活跃时段 {win['start']}-{win['end']}")
    if life.get("sleeping"):
        blockers.append("角色正在睡眠")
    threshold = float(cfg.get("energy_threshold", 35) or 35)
    if float(life.get("energy", 0) or 0) < threshold:
        blockers.append(f"精力低于 {threshold:g}%")
    interval = max(1.0, float(cfg.get("proactive_interval_minutes", 180) or 180))
    last = float(state.get("last_at") or 0)
    if not ignore_interval and last and now - last < interval * 60:
        remain = int((interval * 60 - (now - last)) // 60) + 1
        blockers.append(f"距上次创作不足 {interval:g} 分钟（还需约 {remain} 分钟）")
    return not blockers, blockers, {"life": life, "state": state, "window": win}


def _target_user() -> str:
    cfg = _cfg()
    target = str(cfg.get("share_target_id") or "").strip()
    if not target:
        target = str((config.get("platforms.onebot", {}) or {}).get("owner_id") or "").strip()
    return target


def _share(art: dict, probability: float) -> dict:
    cfg = _cfg()
    roll = round(random.uniform(0.0, 100.0), 1)
    out = {"probability": probability, "roll": roll, "attempted": False, "sent": False,
           "reason": ""}
    if not cfg.get("send_to_onebot"):
        out["reason"] = "未开启 OneBot 分享"
        return out
    if not cfg.get("allow_publish"):
        out["reason"] = "未开启对外发布"
        return out
    if roll > probability:
        out["reason"] = "本次随机值高于分享概率"
        return out
    target = _target_user()
    if not target:
        out["reason"] = "未配置接收者 QQ（创作页或接入页）"
        return out
    _ob = config.get("platforms.onebot", {}) or {}
    if not (_ob.get("ws_url") or _ob.get("api_url")):
        out["reason"] = "未配置 OneBot 节点地址"
        return out
    out["attempted"] = True
    try:
        from cross_platform_identity.third_platform import onebot_v11
        result = onebot_v11.send_private_image(target, art.get("url", ""))
        out["sent"] = bool(result.get("ok"))
        out["reason"] = "已发送" if result.get("ok") else str(result.get("error") or result.get("data") or "发送失败")[:160]
    except Exception as exc:
        out["reason"] = str(exc)[:160]
    return out


CHAT_COOLDOWN_KEY = "art_chat_state"
_DRAW_TRIGGERS = [
    re.compile(r"(?:帮我|给我|请|你|能不能|可不可以|可以|能)\s*(?:画|绘制|生成|作画|生图)"),
    re.compile(r"(?:画|绘制|生成|来|整)\s*(?:一|个|张|幅|份|下)\s*(?:画|图|插画|图片|照片)?"),
    re.compile(r"画一下|画出来|作画|生图|插图"),
    re.compile(r"生成.{0,8}(?:图|画|插画|图片)"),
    re.compile(r"(?:来|整).{0,3}(?:张|幅|个).{0,4}(?:图|画)"),
]


def extract_drawing_prompt(text: str) -> str | None:
    """判断是否绘画指令并抽取画面描述；非指令返回 None，指令但无描述返回空串。

    触发词仅在明确请求时生效（如“帮我画/画一张/生成图/作画/画一下”），
    避免普通聊天里出现“画”字就误触发。
    """
    raw = (text or "").strip()
    if not raw or not any(p.search(raw) for p in _DRAW_TRIGGERS):
        # “把刚才说的画出来”一类没有前置请求词的描述
        if not re.search(r"把.{1,80}画(?:出来|下来|成画)", raw):
            return None
    # 冒号后的内容通常就是画面描述
    for sep in ("：", ":", "\n"):
        if sep in raw:
            tail = raw.split(sep, 1)[1].strip()
            if tail:
                raw = tail
                break
    out = re.sub(r"^(?:请|麻烦|你|能不能|可不可以|可以|能|帮我|给我|帮忙|把)\s*", "", raw)
    out = re.sub(r"^(?:画|绘制|生成|作画|生图|来|整)\s*", "", out)
    out = re.sub(r"^(?:一|两|几)?\s*(?:个|张|幅|份|只|条|位|头|朵|座|片|棵|本|把|件|段|下|一下)\s*", "", out)
    out = re.sub(r"^(?:画|图|插画|图片|照片)\s*", "", out)
    out = re.sub(r"(?:画)?(?:出来|下来|一下)\s*$", "", out)
    out = re.sub(r"(?:吧|呗|吗|呢|呀|啊|谢谢)\s*$", "", out)
    out = out.strip(" ，,。.!！~～")
    return out[:500]


def chat_draw_allowed(now: float | None = None) -> tuple[bool, str]:
    """低精力时降低聊天画图频率：正常 30 秒冷却，精力 <35 时 5 分钟冷却。"""
    now = time.time() if now is None else float(now)
    state = db.get_kv(CHAT_COOLDOWN_KEY) or {}
    last = float(state.get("last_at") or 0)
    life = _life()
    energy = float(life.get("energy", 0) or 0)
    cooldown = 300 if energy < float(_cfg().get("energy_threshold", 35) or 35) else 30
    if last and now - last < cooldown:
        remain = int((cooldown - (now - last)) // 60) + 1
        return False, f"每次画图会消耗精力，约 {remain} 分钟后再试"
    return True, ""


def note_chat_draw(now: float | None = None) -> None:
    db.set_kv(CHAT_COOLDOWN_KEY, {"last_at": time.time() if now is None else float(now)})


def tick(now: float | None = None, force: bool = False) -> dict:
    """生命心跳入口。返回是否创作、阻塞原因、作品与分享结果。"""
    now = time.time() if now is None else float(now)
    with _LOCK:
        ok, blockers, ctx = _conditions(now, ignore_interval=force)
        state = ctx["state"]
        if not ok:
            return {"ok": False, "triggered": False, "blockers": blockers,
                    "status": status(now)}
        life = ctx["life"]
        memories = pick_memories(5)
        prompt = build_prompt(memories, life)
        if not prompt:
            state["last_error"] = "没有可用于创作的记忆"
            state["last_reason"] = "没有可用于创作的记忆"
            _save(state)
            return {"ok": False, "triggered": False, "blockers": ["没有可用于创作的记忆"],
                    "status": status(now)}
        if prompt == state.get("last_prompt"):
            memories = pick_memories(5, offset=1)
            prompt = build_prompt(memories, life)
            if not prompt or prompt == state.get("last_prompt"):
                state["last_reason"] = "记忆未变化，跳过重复画面"
                _save(state)
                return {"ok": False, "triggered": False, "blockers": ["记忆未变化，跳过重复画面"],
                        "status": status(now)}
        probability = share_probability(life)
        caption = f"刚刚忽然想把这段记忆画下来：{memories[0]['text'][:38]}"
        art = interaction_complement.generate(
            prompt, style="", source="proactive", caption=caption, share=True)
        if not isinstance(art, dict) or art.get("ok") is False:
            state["last_error"] = str((art or {}).get("error") or "生成失败")[:200]
            state["last_reason"] = state["last_error"]
            _save(state)
            return {"ok": False, "triggered": True, "error": state["last_error"],
                    "status": status(now)}
        try:
            from life_state_flow.energy_emotion_flow import life_state
            life_state.stats["drawings"] = int(life_state.stats.get("drawings", 0)) + 1
            life_state.consume_activity(2.0, "medium")
            life_state.save()
        except Exception:
            pass
        share = _share(art, probability)
        if share.get("sent"):
            try:
                from life_state_flow.energy_emotion_flow import life_state
                life_state.stats["drawings_shared"] = int(life_state.stats.get("drawings_shared", 0)) + 1
                life_state.save()
            except Exception:
                pass
        state.update({
            "last_at": now, "last_prompt": prompt, "last_art_id": art.get("id"),
            "last_share": share, "last_probability": probability, "last_roll": share.get("roll"),
            "last_memories": [{"id": m.get("id"), "text": m.get("text")} for m in memories],
            "last_error": "", "last_reason": "已创作",
            "manual_runs": int(state.get("manual_runs") or 0) + (1 if force else 0),
        })
        _save(state)
        try:
            from global_base.event_bus import bus
            bus.publish("art.proactive", {"art": art, "share": share}, source="art_creation")
        except Exception:
            pass
        log.info("主动创作完成", {"art_id": art.get("id"), "share": share.get("reason"),
                                "probability": probability})
        return {"ok": True, "triggered": True, "art": art, "share": share,
                "prompt": prompt, "memories": memories, "status": status(now)}


def status(now: float | None = None) -> dict:
    now = time.time() if now is None else float(now)
    cfg = _cfg()
    life = _life()
    win = _window(now)
    state = _state()
    ready, why = interaction_complement.is_ready()
    interval = max(1.0, float(cfg.get("proactive_interval_minutes", 180) or 180))
    next_at = 0.0
    if state.get("last_at"):
        next_at = float(state["last_at"]) + interval * 60
    if not win["inside"]:
        next_at = 0.0
    blockers = []
    if not cfg.get("enabled"):
        blockers.append("绘画功能未开启")
    if not cfg.get("active_creation"):
        blockers.append("主动创作开关未开启")
    if not ready:
        blockers.append(why)
    if not win["inside"]:
        blockers.append("不在活跃时段")
    if life.get("sleeping"):
        blockers.append("角色正在睡眠")
    threshold = float(cfg.get("energy_threshold", 35) or 35)
    if float(life.get("energy", 0) or 0) < threshold:
        blockers.append(f"精力低于 {threshold:g}%")
    return {
        "enabled": bool(cfg.get("enabled")),
        "active_creation": bool(cfg.get("active_creation")),
        "ready": ready, "ready_reason": why,
        "window": win, "inside_window": win["inside"],
        "energy": round(float(life.get("energy", 0) or 0), 1),
        "energy_threshold": threshold,
        "sleeping": bool(life.get("sleeping")),
        "emotion": life.get("emotion"),
        "valence": life.get("valence"),
        "share_probability": share_probability(life),
        "interval_minutes": interval,
        "next_at": next_at or None,
        "blockers": blockers,
        "config": cfg,
        "last_at": state.get("last_at"), "last_art_id": state.get("last_art_id"),
        "last_share": state.get("last_share"), "last_error": state.get("last_error"),
        "last_reason": state.get("last_reason"), "last_prompt": state.get("last_prompt"),
        "last_memories": state.get("last_memories"),
        "last_probability": state.get("last_probability"),
        "last_roll": state.get("last_roll"),
        "manual_runs": state.get("manual_runs", 0),
    }


def reset_state() -> dict:
    _save({})
    return status()


def install() -> None:
    """由生命周期钩子安装；实际调度在 life_cycle_tick 的 60 秒节拍里执行。"""
    try:
        from global_base.lifecycle_hooks import hooks
        hooks.register("on_tick", _on_tick, priority=35, source="art_creation")
    except Exception:
        pass


def _on_tick(event) -> None:
    return None


__all__ = ["tick", "status", "reset_state", "pick_memories", "build_prompt",
           "share_probability", "install"]
