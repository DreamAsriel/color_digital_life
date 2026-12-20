"""精力 & 情绪自然流转：生命状态核心状态机（含睡眠、饥饿、日记与离线推演）。"""
from __future__ import annotations

import datetime as dt
import math
import random
import threading
import time

from global_base.config import config
from global_base.event_bus import bus
from global_base.events import (EV_DIARY, EV_DREAM, EV_HUNGER, EV_SLEEP, EV_STATE_UPDATE)
from global_base.observability.logger_core import log
from global_base.utils import time_utils
from global_base.database.base_db import db

from core_basic_capability.emotion_system import emotion_perceive, emotion_state
from life_state_flow.bio_clock_sleep import nap_recovery, schedule
from life_state_flow.dream_system import dream_prob, dream_trigger_notify, nightmare
from life_state_flow import hunger_state
from life_state_flow.hunger_state import feed as do_feed, gain as hunger_gain
from life_state_flow.offline_sim import offline_calc, snapshot_base


class LifeState:
    def __init__(self):
        self._lock = threading.RLock()
        self.energy = float(config.get("life.energy", 80))
        self.hunger = float(config.get("life.hunger", 25))
        self.valence = 0.18
        self.arousal = 0.32
        # 精力/情绪开发方案（双轨、睡眠债、心情、控制感、关系温度、压力）
        cap = float(config.get("life.energy_cap", 120))
        self.energy_cap = max(100.0, cap)
        init_energy = max(0.0, min(self.energy_cap, self.energy))
        self.physical_energy = init_energy
        self.mental_energy = init_energy
        self.energy = init_energy
        self.sleep_debt = 0.0
        self.mood_valence = 0.18
        self.mood_arousal = 0.32
        self.baseline_valence = float(config.get("life.emotion_baseline_valence", 0.18))
        self.control = 0.55
        self.relationship_warmth = 0.5
        self.stress = 0.0
        self.last_emotion_update = time.time()
        self.last_rumination_at = 0.0
        self.chat_run_started = 0.0
        self.achievement_day = ""
        self.achievement_recovered = 0.0
        self.recovery_lag_until = 0.0
        self.sleep_delay_until = 0.0
        self.sleep_delay_day = ""
        self.last_emotion_sources: dict[str, list[float]] = {}
        self.env_mood_day = ""
        self.env_mood_delta = 0.0
        self.sleeping = False
        self.sleep_kind = ""
        self.sleep_started = 0.0
        self.sleep_until = 0.0
        self.sleep_reason = ""
        self.last_interaction = time.time()
        self.last_tick = time.time()
        self.started_at = time.time()
        self.diary_done = ""
        self.last_dream: dict | None = None
        self.offline_info: dict | None = None
        self.sleep_inbox_read = True
        self.last_nightmare_notice = None
        self.last_think_at = 0.0
        self.first_started_at = time.time()
        self.last_feed_at = 0.0
        self.last_auto_feed_at = 0.0
        self.last_school_settlement = ""
        self.last_auto_feed = None
        self.stats = {"messages": 0, "feeds": 0, "naps": 0, "sleeps": 0, "auto_feeds": 0,
                      "drawings": 0, "drawings_shared": 0}
        self._load()

    # ---------------- 生命周期 ----------------
    def _load(self) -> None:
        snap = snapshot_base.load()
        if not snap:
            log.info("生命状态初始化（首次启动）", {"energy": self.energy, "hunger": self.hunger})
            self.save()
            return
        offline = max(0.0, time.time() - float(snap.get("saved_at", time.time())))
        sim = offline_calc.simulate(snap, offline)
        self.energy = float(sim["energy"])
        self.physical_energy = float(sim.get("physical_energy", self.energy))
        self.mental_energy = float(sim.get("mental_energy", self.energy))
        self.sleep_debt = float(sim.get("sleep_debt", snap.get("sleep_debt", 0.0)) or 0.0)
        self.mood_valence = float(sim.get("mood_valence", snap.get("mood_valence", 0.18)))
        self.mood_arousal = float(sim.get("mood_arousal", snap.get("mood_arousal", 0.32)))
        self.control = float(snap.get("control", 0.55))
        self.relationship_warmth = float(snap.get("relationship_warmth", 0.5))
        self.stress = float(snap.get("stress", 0.0) or 0.0)
        self.chat_run_started = float(snap.get("chat_run_started", 0.0) or 0.0)
        self.achievement_day = str(snap.get("achievement_day") or "")
        self.achievement_recovered = float(snap.get("achievement_recovered", 0.0) or 0.0)
        self.recovery_lag_until = float(snap.get("recovery_lag_until", 0.0) or 0.0)
        self.sleep_delay_until = float(snap.get("sleep_delay_until", 0.0) or 0.0)
        self.sleep_delay_day = str(snap.get("sleep_delay_day") or "")
        self.last_emotion_update = time.time()
        self.hunger = max(0.0, min(hunger_state.MAX_SATIETY, float(sim["hunger"])))
        self.valence = float(sim["valence"])
        self.arousal = float(sim["arousal"])
        self.first_started_at = float(snap.get("first_started_at") or snap.get("started_at") or time.time())
        self.last_feed_at = float(snap.get("last_feed_at") or 0.0)
        self.last_school_settlement = str(snap.get("last_school_settlement") or "")
        self.sleeping = bool(sim.get("sleeping", False))
        self.sleep_until = float(sim.get("sleep_until", 0.0) or 0.0)
        self.sleep_kind = str(sim.get("sleep_kind") or "") if self.sleeping else ""
        self.sleep_started = float(snap.get("sleep_started", 0.0) or 0.0)
        self.sleep_reason = str(snap.get("sleep_reason") or "") if self.sleeping else ""
        self.offline_info = {
            "offline_seconds": round(offline, 1),
            "ignored": sim["ignored"],
            "summary": sim["summary"],
            "hours": sim["hours"],
        }
        if not sim["ignored"]:
            log.info("离线状态推演完成", {"offline": time_utils.humanize_seconds(offline), "summary": sim["summary"]})
            db.col("events").insert({"kind": "offline_simulation", "text": sim["summary"], "at": time.time()})
        self.save()

    def snapshot(self) -> dict:
        emo = emotion_state.describe(self.valence, self.arousal, self.control,
                                     self.relationship_warmth)
        sat = max(0.0, min(hunger_state.MAX_SATIETY, hunger_state.MAX_SATIETY - self.hunger))
        stage = hunger_state.stage(sat)
        try:
            from life_state_flow import economy
            bal = economy.balance()
        except Exception:
            bal = 0.0
        return {
            "energy": round(self.energy, 1),
            "energy_cap": round(self.energy_cap, 1),
            "effective_energy_cap": round(self._effective_cap(), 1),
            "energy_zone": self.energy_zone(),
            "physical_energy": round(self.physical_energy, 1),
            "mental_energy": round(self.mental_energy, 1),
            "sleep_debt": round(self.sleep_debt, 2),
            "mood_valence_100": round(self.mood_valence * 100, 1),
            "mood_arousal_100": round(self.mood_arousal * 100, 1),
            "baseline_valence_100": round(self.baseline_valence * 100, 1),
            "control_100": round(self.control * 100, 1),
            "relationship_warmth_100": round(self.relationship_warmth * 100, 1),
            "stress_100": round(self.stress * 100, 1),
            "recovery_lag_remaining": round(max(0.0, self.recovery_lag_until - time.time()), 1),
            "sleep_delay_remaining": round(max(0.0, self.sleep_delay_until - time.time()), 1),
            "hunger": round(self.hunger, 1),
            "satiety": round(sat, 1),
            "hunger_state": stage["id"],
            "hunger_stage": stage["name"],
            "hunger_stage_desc": stage["desc"],
            "energy_thresholds": {
                "fatigue": float(config.get("life.sleep.day_fatigue_energy", 35)),
                "night_sleep": float(config.get("life.sleep.night_sleep_energy", 20)),
            },
            "cycle": _cycle_info(),
            "valence": round(self.valence, 3),
            "arousal": round(self.arousal, 3),
            "emotion": emo["name"],
            "emotion_color": emo["color"],
            "emotion_intensity": emo["intensity"],
            "emotion_mixed": emo.get("mixed", []),
            "sleeping": self.sleeping,
            "sleep_kind": self.sleep_kind,
            "sleep_reason": self.sleep_reason,
            "sleep_started": self.sleep_started,
            "sleep_until": self.sleep_until,
            "last_interaction": self.last_interaction,
            "last_feed_at": self.last_feed_at,
            "last_auto_feed": self.last_auto_feed,
            "last_school_settlement": self.last_school_settlement,
            "last_dream": self.last_dream,
            "offline": self.offline_info,
            "stats": self.stats,
            "balance": round(bal, 4),
            "saved_at": time.time(),
        }

    def save(self) -> None:
        snapshot_base.save(snapshot_base_state(self))

    def now_ts(self) -> float:
        return time.time()

    # ---------------- 双轨精力与精力分档 ----------------
    def _effective_cap(self) -> float:
        """睡眠债会临时压低精力上限（4 小时债约降低 10 点）。"""
        return max(20.0, float(self.energy_cap) - min(4.0, max(0.0, self.sleep_debt)) * 2.5)

    def _sync_energy(self) -> None:
        """综合精力 = 体力/心力加权；保持 self.energy 兼容旧代码。"""
        cap = self._effective_cap()
        self.physical_energy = max(0.0, min(cap, float(self.physical_energy)))
        self.mental_energy = max(0.0, min(cap, float(self.mental_energy)))
        previous = float(self.energy)
        self.energy = max(0.0, min(cap, self.physical_energy * 0.5 + self.mental_energy * 0.5))
        if previous < 35.0 <= self.energy:
            # 从疲惫区回升后，话多/主动性要滞后 5~10 分钟才跟上。
            lag = float(config.get("life.recovery_lag_seconds", 360))
            self.recovery_lag_until = max(self.recovery_lag_until, time.time() + lag)

    def _adjust_tracks(self, physical_delta: float = 0.0, mental_delta: float = 0.0) -> None:
        with self._lock:
            cap = self._effective_cap()
            self.physical_energy = max(2.0, min(cap, float(self.physical_energy) + physical_delta))
            self.mental_energy = max(2.0, min(cap, float(self.mental_energy) + mental_delta))
            self._sync_energy()

    def _add_energy(self, amount: float, physical_ratio: float = 0.5) -> None:
        """按比例给双轨加精力（不越过当前上限）。"""
        if amount <= 0:
            return
        p = amount * float(physical_ratio)
        m = amount - p
        cap = self._effective_cap()
        # 双轨都向 cap 逼近，任一轨接近满时余量尽量转移给另一轨。
        p_room = max(0.0, cap - self.physical_energy)
        m_room = max(0.0, cap - self.mental_energy)
        p_add, m_add = min(p, p_room), min(m, m_room)
        leftover = (p - p_add) + (m - m_add)
        if leftover > 0:
            if p_room > p_add:
                extra = min(leftover, p_room - p_add)
                p_add += extra
                leftover -= extra
            if leftover > 0 and m_room > m_add:
                m_add += min(leftover, m_room - m_add)
        self.physical_energy = min(cap, self.physical_energy + p_add)
        self.mental_energy = min(cap, self.mental_energy + m_add)
        self._sync_energy()

    def energy_zone(self, value: float | None = None) -> str:
        e = self.energy if value is None else float(value)
        if e < 15:
            return "耗尽"
        if e < 35:
            return "疲惫"
        if e < 75:
            return "正常"
        if e < 100:
            return "充足"
        return "充沛"

    def _decay_emotion(self, hours: float, sleeping: bool = False) -> None:
        if hours <= 0:
            return
        if sleeping:
            # 夜间有效半衰期约 3h（2~4h）；小睡只轻微缓和。
            if self.sleep_kind == "nap":
                k = 1.0 - math.pow(0.5, hours / 8.0)
            else:
                k = 1.0 - math.pow(0.5, hours / 3.0)
            self.valence += (self.mood_valence - self.valence) * k
            self.arousal += (self.mood_arousal - self.arousal) * k
            self.stress = max(0.0, self.stress - hours * (0.08 if self.sleep_kind == "nap" else 0.15))
        else:
            # 正面半衰期约 30 分钟、负面约 75 分钟、唤醒约 15 分钟。
            v_half = 0.5 if self.valence >= self.mood_valence else 1.25
            k_v = 1.0 - math.pow(0.5, hours / v_half)
            k_a = 1.0 - math.pow(0.5, hours / 0.25)
            self.valence += (self.mood_valence - self.valence) * k_v
            self.arousal += (self.mood_arousal - self.arousal) * k_a
        # 心情半衰期约 8 小时（方案：即时情绪 30~90 分钟、心情 8h、底色周级）。
        k_mood = 1.0 - math.pow(0.5, hours / 8.0)
        self.mood_valence += (self.baseline_valence - self.mood_valence) * k_mood
        self.mood_arousal += (0.32 - self.mood_arousal) * k_mood
        cap = self._effective_cap()
        self.energy = max(0.0, min(cap, self.energy))

    def mental_cost(self, amount: float, reason: str = "thinking") -> None:
        """思考、日记、创作等内容性活动直接扣心力。"""
        if amount <= 0:
            return
        with self._lock:
            self._adjust_tracks(-float(amount) * 0.25, -float(amount))
            log.debug("心力消耗", {"amount": amount, "reason": reason})
            self.save()

    def recover_mental(self, amount: float, reason: str = "achievement") -> float:
        """成就/正反馈恢复心力，每天有上限，避免被刷。"""
        if amount <= 0:
            return 0.0
        with self._lock:
            day = time_utils.now().strftime("%Y-%m-%d")
            if self.achievement_day != day:
                self.achievement_day = day
                self.achievement_recovered = 0.0
            cap = float(config.get("life.mental_recovery_daily_cap", 10.0))
            allowed = max(0.0, cap - self.achievement_recovered)
            gain = min(float(amount), allowed)
            if gain <= 0:
                return 0.0
            self.achievement_recovered += gain
            self._adjust_tracks(0.0, gain)
            log.debug("心力恢复", {"amount": gain, "reason": reason})
            return gain

    # ---------------- 主循环 ----------------
    def tick(self) -> None:
        with self._lock:
            now = time.time()
            dt = max(0.0, now - self.last_tick)
            if dt < 1.0:
                return
            self.last_tick = now
            if self.sleeping:
                self._sleep_tick(dt, now)
            else:
                self._awake_tick(dt, now)
            self._auto_feed_if_needed()
            state_timeline_sample(self)
            bus.publish(EV_STATE_UPDATE, self.snapshot(), source="life_state")

    def _school_active(self) -> bool:
        """环境轮转开启且当前位于学校时，学校不主动结算精力/饱食。"""
        try:
            from life_state_flow.virtual_env import env_rotation, env_sim
            return bool(env_rotation.enabled() and env_sim.config_state().get("scene") == "school")
        except Exception:
            return False

    def _awake_tick(self, dt: float, now: float) -> None:
        hours = dt / 3600.0
        in_school = self._school_active()
        level = schedule.activity_for(time_utils.now().hour)
        decay = float(config.get("life.energy_decay_per_hour", 4.2)) * schedule.factor(level)
        # 夜间醒着消耗更快（熬夜代价）。
        if schedule.is_night(time_utils.now().hour):
            decay *= 1.25
        if not in_school:
            # 体力占 60%，心力占 40%；高唤醒与压力主要额外耗心力。
            extra_mental = (0.30 * self.arousal + 0.40 * self.stress) * hours
            self._adjust_tracks(-decay * hours * 0.6, -decay * hours * 0.4 - extra_mental)
            self.hunger = hunger_state.hunger_from_satiety(min(
                hunger_state.MAX_SATIETY, hunger_state.satiety(self.hunger) + hunger_gain(hours, self.energy)))
        self._decay_emotion(hours, sleeping=False)
        # 时间会缓慢消化压力，控制感回到日常基线。
        self.stress = max(0.0, self.stress - hours * 0.03)
        self.control += (0.55 - self.control) * min(1.0, hours * 0.5)
        if not in_school:
            try:
                mod = _cycle_modifiers()
                self._adjust_tracks(mod.get("energy_per_hour", 0.0) * hours * 0.6,
                                    mod.get("energy_per_hour", 0.0) * hours * 0.4)
                self.valence = max(-1.0, min(1.0, self.valence + mod.get("valence_bias", 0.0) * hours * 0.5))
            except Exception:
                pass
            # 独处时压力带来的反刍（每 30 分钟最多一次，强度远小于真实对话）。
            if (self.stress > 0.25 and now - self.last_interaction > 1800
                    and now - self.last_rumination_at > 1800):
                self.last_rumination_at = now
                self.valence = max(-1.0, self.valence - 0.02 * self.stress)
                self.arousal = min(1.0, self.arousal + 0.01 * self.stress)
                self.mood_valence = max(-1.0, self.mood_valence - 0.004 * self.stress)
        self._sync_energy()

        cfg = config.get("life.sleep", {})
        hour = time_utils.now().hour
        idle_min = (now - self.last_interaction) / 60.0

        if schedule.is_night(hour) and self.energy < float(cfg.get("night_sleep_energy", 20)):
            self.begin_sleep("night", "夜里精力见底，撑不住了")
        elif (not schedule.is_night(hour)) and self.energy < float(cfg.get("day_fatigue_energy", 35)) and idle_min >= float(cfg.get("nap_idle_minutes", 10)):
            self.begin_nap()
        elif schedule.is_night(hour) and self._past_sleep_time(now):
            # 方案：到点且精力 < 70 就睡；>= 70 可延后 30~60 分钟，但延迟有上限。
            if self.energy < 70:
                self.begin_sleep("night", "到了平时的睡觉时间")
            else:
                day_key = time_utils.now().date().isoformat()
                if self.sleep_delay_day != day_key or now >= self.sleep_delay_until:
                    if self.sleep_delay_day != day_key:
                        self.sleep_delay_day = day_key
                        self.sleep_delay_until = now + random.uniform(30.0, 60.0) * 60.0
                    else:
                        self.begin_sleep("night", "虽然还不太困，但不能再拖了")

    def _past_sleep_time(self, now: float) -> bool:
        st = schedule.sleep_time_for(time_utils.now().date())
        return time_utils.now() >= st

    def _sleep_tick(self, dt: float, now: float) -> None:
        hours = dt / 3600.0
        if self.sleep_kind == "nap":
            total_seconds = max(1.0, self.sleep_until - self.sleep_started)
            total_min = total_seconds / 60.0
            total_gain = nap_recovery.recover(total_min)
            elapsed = max(0.0, min(total_seconds, now - self.sleep_started))
            prev_elapsed = max(0.0, elapsed - dt)
            gain = total_gain * (elapsed / total_seconds - prev_elapsed / total_seconds)
            # 小睡主要恢复体力，对心力只做轻微缓和。
            self._add_energy(max(0.0, gain), 0.7)
            self.hunger = hunger_state.hunger_from_satiety(min(
                hunger_state.MAX_SATIETY, hunger_state.satiety(self.hunger) + hunger_gain(hours * 0.5, self.energy)))
            self._decay_emotion(hours, sleeping=True)
        else:
            rate = float(config.get("life.sleep_recovery_per_hour", 12.0))
            elapsed_h = max(0.0, (now - self.sleep_started) / 3600.0)
            prev_h = max(0.0, elapsed_h - hours)
            # 非线性夜间恢复：前 2 小时快，之后递减；7.5~8h 总恢复约 70~85 点。
            cumulative = rate * 1.9 * 4.0 * (1.0 - math.exp(-elapsed_h / 4.0))
            prev_cumulative = rate * 1.9 * 4.0 * (1.0 - math.exp(-prev_h / 4.0))
            self._add_energy(max(0.0, cumulative - prev_cumulative), 0.6)
            self.hunger = hunger_state.hunger_from_satiety(min(
                hunger_state.MAX_SATIETY, hunger_state.satiety(self.hunger) + hunger_gain(hours, self.energy)))
            self._decay_emotion(hours, sleeping=True)
        if now >= self.sleep_until:
            self.end_sleep()

    # ---------------- 睡眠 ----------------
    def begin_sleep(self, kind: str = "night", reason: str = "") -> dict:
        with self._lock:
            if self.sleeping:
                return self.snapshot()
            self.sleeping = True
            self.sleep_kind = kind
            self.sleep_reason = reason
            self.sleep_started = time.time()
            now_dt = time_utils.now()
            if kind == "night":
                wake_day = now_dt.date() if now_dt.hour < 12 else now_dt.date() + dt.timedelta(days=1)
                self.sleep_until = time.mktime(schedule.wake_time_for(wake_day).timetuple())
            else:
                minutes = nap_recovery.nap_duration_minutes()
                self.sleep_until = self.sleep_started + minutes * 60
            self.stats["sleeps"] += 1
            self._roll_dream()
            bus.publish(EV_SLEEP, {"state": "asleep", "kind": kind, "reason": reason,
                                   "until": self.sleep_until}, source="life_state")
            log.info("进入睡眠", {"kind": kind, "reason": reason,
                                 "until": time.strftime("%H:%M", time.localtime(self.sleep_until))})
            self.save()
            return self.snapshot()

    def begin_nap(self) -> dict:
        snap = self._nap_impl()
        return snap

    def _nap_impl(self) -> dict:
        with self._lock:
            if self.sleeping:
                return self.snapshot()
            self.sleeping = True
            self.sleep_kind = "nap"
            self.sleep_reason = "有点困，小睡一会儿"
            self.sleep_started = time.time()
            minutes = nap_recovery.nap_duration_minutes()
            self.sleep_until = self.sleep_started + minutes * 60
            self.stats["naps"] += 1
            self.last_dream = {"dream": False, "kind": "nap", "text": "小睡无梦"}
            bus.publish(EV_SLEEP, {"state": "asleep", "kind": "nap", "reason": self.sleep_reason,
                                   "until": self.sleep_until}, source="life_state")
            log.info("开始小睡", {"minutes": minutes})
            self.save()
            return self.snapshot()

    def end_sleep(self, forced: bool = False) -> dict:
        with self._lock:
            if not self.sleeping:
                return self.snapshot()
            kind = self.sleep_kind
            self.sleeping = False
            self.sleep_kind = ""
            penalized = None
            dream = self.last_dream or {}
            if dream.get("nightmare"):
                penalized = nightmare.apply(self, {
                    "night_wake": bool(dream.get("night_wake")),
                    "text": dream.get("text", ""),
                })
            slept_h = max(0.0, (time.time() - self.sleep_started) / 3600.0) if self.sleep_started else 0.0
            if kind == "nap":
                if slept_h >= 0.5:
                    self.sleep_debt = max(0.0, self.sleep_debt - 0.1)
            elif slept_h > 0.05:
                if slept_h < 7.5:
                    self.sleep_debt = min(4.0, self.sleep_debt + (7.5 - slept_h) * 0.8)
                else:
                    self.sleep_debt = max(0.0, self.sleep_debt - min(1.0, (slept_h - 7.5) * 0.2 + 0.2))
            self.sleep_started = 0.0
            self.sleep_until = 0.0
            self.sleep_delay_until = 0.0
            self.sleep_delay_day = ""
            self.valence = min(1.0, self.valence + 0.12)
            self._add_energy(3.0, 0.5)
            # 醒来时只保留部分心情余感；不把状态瞬间重置成满格。
            self.mood_valence = max(-1.0, min(1.0, self.mood_valence + 0.03))
            self._decay_emotion(0.05, sleeping=True)
            bus.publish(EV_SLEEP, {"state": "awake", "kind": kind, "penalty": penalized,
                                   "sleep_debt": round(self.sleep_debt, 2)}, source="life_state")
            log.info("醒来", {"kind": kind, "energy": round(self.energy, 1)})
            self._flush_sleep_inbox(kind)
            self.save()
            return self.snapshot()

    def _flush_sleep_inbox(self, kind: str) -> None:
        """睡眠期间收到的消息，醒来后统一送达（含睡眠过程与梦境）。"""
        try:
            inbox = [m for m in db.col("sleep_inbox").all() if not m.get("read")]
        except Exception:
            return
        if not inbox:
            return
        dream = self.last_dream or {}
        dream_text = ""
        if dream.get("nightmare"):
            dream_text = f"睡得不太好，梦见{dream.get('text', '')[:30]}。"
        elif dream.get("dream"):
            dream_text = "做了个梦，醒来还有点恍惚。"
        else:
            dream_text = "睡得还算安稳。"
        lines = [f"我醒了。{dream_text}"]
        lines.append("你在我睡着的时候说了：")
        for m in inbox[:5]:
            lines.append(f"「{(m.get('text') or '')[:60]}」")
        if len(inbox) > 5:
            lines.append(f"……还有 {len(inbox) - 5} 条。")
        text = "\n".join(lines)
        db.col("outbox").insert({"channel": "private", "text": text, "kind": "wake_summary",
                                 "read": False, "at": time.time()})
        for m in inbox:
            db.col("sleep_inbox").update(m["id"], {"read": True})
        log.info("唤醒消息已生成", {"count": len(inbox), "kind": kind})

    def _roll_dream(self) -> None:
        negatives = [m for m in db.col("memories").all() if float(m.get("valence", 0)) < -0.2]
        neg = dream_prob.negative_intensity(negatives)
        result = dream_prob.roll("night", neg)
        if not result.get("dream"):
            self.last_dream = {"dream": False, "kind": "night"}
            return
        if result.get("nightmare"):
            text = nightmare.make_content(negatives)
            self.last_dream = {"dream": True, "nightmare": True, "text": text, "at": time.time(),
                              "night_wake": random.random() < 0.5}
            dream_trigger_notify.notify(self, text)
        else:
            self.last_dream = {"dream": True, "nightmare": False, "good": result.get("good", True),
                               "text": "梦见天气很好，走了很长一段路，风是暖的。", "at": time.time()}
        db.col("dreams").insert({"kind": self.sleep_kind, "result": self.last_dream})
        bus.publish(EV_DREAM, self.last_dream, source="life_state")

    # ---------------- 交互 ----------------
    def interact(self, energy_cost: float | None = None, hunger_level: str = "low",
                 text: str = "") -> None:
        """与用户交互：按消息长度/内容计算消耗。

        - 未传 energy_cost 时根据 text 分档：短句 0.2~0.4、普通 0.5~0.8、
          长文/安慰/冲突 1~2；
        - 连续聊天每多 30 分钟，后续消耗递增（上限 1.5 倍）；
        - 对话主要消耗心力，体力只承担较小部分。
        """
        with self._lock:
            now = time.time()
            continuous_min = 0.0
            if self.last_interaction and now - self.last_interaction <= 600:
                if not self.chat_run_started:
                    self.chat_run_started = self.last_interaction
                continuous_min = max(0.0, (now - self.chat_run_started) / 60.0)
            else:
                self.chat_run_started = now
            if energy_cost is None:
                cost = _message_energy_cost(text, continuous_min)
            else:
                cost = max(0.0, float(energy_cost))
                if continuous_min >= 30:
                    cost *= 1.0 + min(0.5, (continuous_min - 30.0) / 60.0 * 0.15)
            self.last_interaction = now
            self._adjust_tracks(-cost * 0.3, -cost * 0.7)
            spent = hunger_state.energy_hunger_cost(cost, hunger_level)
            self.hunger = hunger_state.hunger_from_satiety(max(
                0.0, hunger_state.satiety(self.hunger) - spent))
            self.stats["messages"] += 1
            self._auto_feed_if_needed()

    def consume_activity(self, energy_cost: float, level: str = "medium",
                         mental_ratio: float = 0.6, reason: str = "") -> dict:
        """中/高能耗行为入口（绘画、游戏、学习、运动、思考等）。"""
        with self._lock:
            energy_cost = max(0.0, float(energy_cost or 0.0))
            mr = max(0.0, min(1.0, float(mental_ratio)))
            self._adjust_tracks(-energy_cost * (1.0 - mr), -energy_cost * mr)
            spent = hunger_state.energy_hunger_cost(energy_cost, level)
            self.hunger = hunger_state.hunger_from_satiety(max(
                0.0, hunger_state.satiety(self.hunger) - spent))
            self.last_interaction = time.time()
            if reason:
                log.debug("活动消耗", {"cost": energy_cost, "reason": reason, "level": level})
            self.save()
            return {"energy": round(self.energy, 1), "satiety": round(
                hunger_state.satiety(self.hunger), 1), "satiety_spent": round(spent, 2)}

    def feed(self, food: str) -> dict:
        """不受余额校验的直接投喂（内部/兼容旧接口）。WebUI 投喂走 feed_paid。"""
        with self._lock:
            sat_before = hunger_state.satiety(self.hunger)
            self.hunger, value = do_feed(self.hunger, food)
            self.valence = min(1.0, self.valence + 0.06)
            self._add_energy(_feed_energy_gain(sat_before), 0.8)
            self.stats["feeds"] += 1
            self.last_feed_at = time.time()
            self.last_satiety_gain = value
            bus.publish(EV_HUNGER, {"hunger": self.hunger, "food": food}, source="life_state")
            log.info("投喂", {"food": food, "value": value, "hunger": round(self.hunger, 1)})
            self.save()
            return self.snapshot()

    def feed_paid(self, food: str) -> dict:
        """WebUI/商场投喂入口：校验过饱、余额扣费、记录最近投喂时间。"""
        from life_state_flow import economy
        with self._lock:
            sat = hunger_state.satiety(self.hunger)
            can, hint = hunger_state.can_feed(sat)
            if can and sat >= 105:
                return {"ok": False, "error": "吃得太饱啦～", "code": "too_full", **self.snapshot()}
            if not can:
                return {"ok": False, "error": hint, "code": "overfull", **self.snapshot()}
            price = hunger_state.price(food)
            ok, pay = economy.spend(price, f"投喂：{food}")
            if not ok:
                return {"ok": False, "error": "余额不足", "code": "insufficient_balance",
                        "short": pay.get("short", 0), **self.snapshot()}
            sat_before = hunger_state.satiety(self.hunger)
            self.hunger, value = do_feed(self.hunger, food)
            self.valence = min(1.0, self.valence + 0.06)
            self._add_energy(_feed_energy_gain(sat_before), 0.8)
            self.stats["feeds"] += 1
            self.last_feed_at = time.time()
            self.last_satiety_gain = value
            bus.publish(EV_HUNGER, {"hunger": self.hunger, "food": food}, source="life_state")
            log.info("付费投喂", {"food": food, "value": value, "price": price,
                                  "hunger": round(self.hunger, 1)})
            self.save()
            return {"ok": True, "value": value, "price": price, **self.snapshot()}

    def _auto_feed_if_needed(self) -> dict | None:
        """极度饥饿（E <= 15）时用余额自动买食物，并向用户解释。"""
        from life_state_flow import economy
        if hunger_state.satiety(self.hunger) > 15:
            return None
        with self._lock:
            last = None
            for _ in range(3):
                sat = hunger_state.satiety(self.hunger)
                if sat > 15:
                    break
                bal = economy.balance()
                pick = hunger_state.auto_feed_choice(sat, bal)
                if not pick:
                    break
                ok, _pay = economy.spend(pick["price"], f"极度饥饿自动购买：{pick['name']}")
                if not ok:
                    break
                self.hunger, gained = do_feed(self.hunger, pick["name"])
                self.stats["auto_feeds"] += 1
                now = time.time()
                self.last_auto_feed_at = now
                self.last_auto_feed = {"food": pick["name"], "price": pick["price"],
                                       "at": now, "balance": economy.balance()}
                last = self.last_auto_feed
                msg = (f"我快饿得不行了……我用你的余额买了「{pick['name']}」吃，"
                       f"花了 {pick['price']} 金币，现在余额 {economy.balance():.2f}。")
                try:
                    db.col("outbox").insert({"channel": "private", "text": msg, "kind": "auto_feed",
                                             "read": False, "at": now})
                except Exception:
                    pass
                bus.publish(EV_HUNGER, {"hunger": self.hunger, "food": pick["name"],
                                        "auto": True}, source="life_state")
                log.info("极度饥饿自我投喂", {"food": pick["name"], "price": pick["price"]})
            if last:
                self.save()
                return last
            return None

    def adjust_satiety(self, delta: float, reason: str = "", event: str = "") -> dict:
        """按事件调整饱食度（负数为消耗、正数为恢复），上限 110。"""
        with self._lock:
            before = hunger_state.satiety(self.hunger)
            after = max(0.0, min(hunger_state.MAX_SATIETY, before + float(delta or 0.0)))
            self.hunger = hunger_state.hunger_from_satiety(after)
            self.last_satiety_delta = round(after - before, 2)
            self.last_satiety_reason = reason
            bus.publish(EV_HUNGER, {"hunger": self.hunger, "delta": self.last_satiety_delta,
                                    "reason": reason, "event": event}, source="life_state")
            log.info("饱食度调整", {"reason": reason, "event": event,
                                  "delta": self.last_satiety_delta, "satiety": round(after, 1)})
            if self.last_satiety_delta < 0:
                self._auto_feed_if_needed()
            self.save()
            return {"before": round(before, 1), "after": round(after, 1),
                    "delta": self.last_satiety_delta}

    def restore_satiety(self, gain_value: float, reason: str = "恢复") -> dict:
        return self.adjust_satiety(abs(float(gain_value or 0.0)), reason, event="recovery")

    def settle_school_day(self, now: float | None = None) -> dict:
        """17:30 放学时的学校饱食度结算（按最近一次投喂时间分档）。"""
        with self._lock:
            now = time.time() if now is None else float(now)
            day = dt.datetime.fromtimestamp(now).strftime("%Y-%m-%d")
            if self.last_school_settlement == day:
                return {"settled": False, "reason": "今日已结算", "amount": 0}
            # 从未被投喂时，按角色首次启动时间落入与「最近投喂时间」相同的分档。
            feed_reference = self.last_feed_at or self.first_started_at or None
            res = hunger_state.school_deduction(feed_reference, now)
            self.hunger = hunger_state.hunger_from_satiety(max(
                0.0, hunger_state.satiety(self.hunger) - res["amount"]))
            self.last_school_settlement = day
            self.stats["school_settlements"] = self.stats.get("school_settlements", 0) + 1
            bus.publish(EV_HUNGER, {"hunger": self.hunger, "school_settlement": res},
                        source="life_state")
            log.info("学校放学饱食结算", {"date": day, **res})
            self._auto_feed_if_needed()
            self.save()
            return {"settled": True, **res, "satiety": round(
                hunger_state.satiety(self.hunger), 1)}

    def shift_emotion(self, dv: float, da: float, reason: str = "", source: str = "",
                      control_delta: float = 0.0, relation_delta: float | None = None,
                      stress_delta: float | None = None) -> dict:
        """情绪偏移：带重复刺激适应、精力耦合、心情低通与社会缓冲。"""
        with self._lock:
            now = time.time()
            scale = 1.0
            if source:
                stamps = [t for t in self.last_emotion_sources.get(source, []) if now - t < 300]
                stamps.append(now)
                n = len(stamps)
                scale = 1.0 if n == 1 else (0.6 if n == 2 else (0.4 if n == 3 else 0.25))
                self.last_emotion_sources[source] = stamps[-4:]
                if len(self.last_emotion_sources) > 64:
                    # 只保留最近 5 分钟内仍有记录的来源。
                    self.last_emotion_sources = {
                        k: v for k, v in self.last_emotion_sources.items()
                        if v and now - v[-1] < 300
                    }
            env_event = reason in ("weather", "env", "env_tick", "env_event")
            if env_event:
                day = time_utils.now().strftime("%Y-%m-%d")
                if self.env_mood_day != day:
                    self.env_mood_day = day
                    self.env_mood_delta = 0.0
                budget = max(0.0, 0.10 - self.env_mood_delta)  # 全天累计不超过 10 分（0.10）
                mood_d = max(-budget, min(budget, dv * 0.2))
                self.mood_valence = max(-1.0, min(1.0, self.mood_valence + mood_d))
                self.env_mood_delta += abs(mood_d)
                dv, da = dv * 0.25, da * 0.25

            if self.energy < 35:
                dv *= 1.3 if dv < 0 else 0.7
            if self.sleep_debt > 2.0:
                dv *= 0.8
                da *= 0.85
            self.valence, self.arousal = emotion_state.shift(self.valence, self.arousal, dv * scale, da * scale)
            # 心情是即时情绪的低通积分，不能一次被顶满。
            self.mood_valence += (self.valence - self.mood_valence) * 0.08
            self.mood_arousal += (self.arousal - self.mood_arousal) * 0.04
            if stress_delta is None:
                stress_delta = abs(dv * scale) * 0.35 if dv < 0 else -abs(dv * scale) * 0.15
            self.stress = max(0.0, min(1.0, self.stress + stress_delta))
            if control_delta:
                self.control = max(0.0, min(1.0, self.control + control_delta))
            elif dv * scale < -0.08 and da * scale > 0.05:
                self.control = max(0.0, min(1.0, self.control - abs(dv * scale) * 0.22))
            if relation_delta is None:
                relation_delta = dv * scale * 0.04 if reason == "chat" else 0.0
            if relation_delta:
                self.relationship_warmth = max(0.0, min(1.0, self.relationship_warmth + relation_delta))
            # 被夸/被理解/达成目标会小幅恢复心力，单日封顶。
            if dv * scale > 0.05 and reason in ("chat", "praise", "apology", "achievement"):
                self.recover_mental(min(2.0, abs(dv * scale) * 4.0), reason)
            # 高唤醒本身也会耗心力。
            if da * scale > 0.03:
                self._adjust_tracks(0.0, -min(0.5, abs(da * scale) * 0.8))
            self.last_emotion_update = now
            log.debug("情绪偏移", {"dv": dv, "da": da, "reason": reason,
                                  "scale": scale, "stress": self.stress})
            return emotion_state.current(self.valence, self.arousal)

    def set_values(self, **kwargs) -> dict:
        with self._lock:
            if kwargs.get("energy") is not None and kwargs.get("physical_energy") is None \
                    and kwargs.get("mental_energy") is None:
                # 旧接口只传 energy 时，让双轨同步，保持总精力一致。
                kwargs["physical_energy"] = kwargs["energy"]
                kwargs["mental_energy"] = kwargs["energy"]
            for k, v in kwargs.items():
                if hasattr(self, k) and v is not None:
                    if k in ("physical_energy", "mental_energy"):
                        v = max(0.0, min(float(self.energy_cap), float(v)))
                    setattr(self, k, v)
            self._sync_energy()
            self.save()
            return self.snapshot()

    def awake_summary(self) -> str:
        emo = emotion_state.describe(self.valence, self.arousal, self.control,
                                     self.relationship_warmth)
        sat = hunger_state.satiety(self.hunger)
        return (f"精力 {self.energy:.0f}%（{self.energy_zone()}；体力 {self.physical_energy:.0f}、"
                f"心力 {self.mental_energy:.0f}，睡眠债 {self.sleep_debt:.1f}h），"
                f"饱食度 {sat:.0f}/110（{hunger_state.stage(sat)['name']}），"
                f"情绪：{emo['name']}（{emo['intensity']:.2f}），压力 {self.stress * 100:.0f}")


def _message_energy_cost(text: str, continuous_minutes: float = 0.0) -> float:
    """按消息长度/内容分档计算单次交互消耗。"""
    t = (text or "").strip()
    n = len(t)
    if n == 0:
        base = 0.6
    elif n <= 20:
        base = 0.3
    elif n <= 80:
        base = 0.65
    else:
        base = 1.2
    heavy = ("安慰", "别难过", "抱抱", "对不起", "吵架", "分手", "崩溃", "失眠",
             "焦虑", "压力", "陪我", "听我说", "难受", "痛苦", "委屈", "生气")
    if any(word in t for word in heavy):
        base = max(base, 1.4)
    if n > 220:
        base = min(2.0, max(base, 1.6))
    base = max(0.2, min(2.0, base))
    if continuous_minutes >= 30:
        base *= 1.0 + min(0.5, (continuous_minutes - 30.0) / 60.0 * 0.15)
    return round(base, 3)


def _feed_energy_gain(satiety_before: float) -> float:
    """进食恢复 3~8 点，越饱收益越低。"""
    sat = max(0.0, min(110.0, float(satiety_before or 0.0)))
    return round(max(3.0, min(8.0, 8.0 - sat / 110.0 * 5.0)), 2)


def _cycle_info() -> dict:
    try:
        from life_state_flow import cycle_state
        return cycle_state.info()
    except Exception:
        return {"enabled": False, "phase": "未设置", "defined": False}


def _cycle_modifiers() -> dict:
    try:
        from life_state_flow import cycle_state
        return cycle_state.modifiers()
    except Exception:
        return {"energy_per_hour": 0.0, "valence_bias": 0.0}


def snapshot_base_state(state: LifeState) -> dict:
    return {
        "energy": state.energy, "physical_energy": state.physical_energy,
        "mental_energy": state.mental_energy, "energy_cap": state.energy_cap,
        "sleep_debt": state.sleep_debt, "mood_valence": state.mood_valence,
        "mood_arousal": state.mood_arousal, "control": state.control,
        "relationship_warmth": state.relationship_warmth, "stress": state.stress,
        "chat_run_started": state.chat_run_started,
        "achievement_day": state.achievement_day,
        "achievement_recovered": state.achievement_recovered,
        "recovery_lag_until": state.recovery_lag_until,
        "sleep_delay_until": state.sleep_delay_until, "sleep_delay_day": state.sleep_delay_day,
        "hunger": state.hunger, "valence": state.valence,
        "arousal": state.arousal, "sleeping": state.sleeping, "sleep_kind": state.sleep_kind,
        "sleep_started": state.sleep_started, "sleep_until": state.sleep_until,
        "sleep_reason": state.sleep_reason,
        "last_interaction": state.last_interaction, "last_dream": state.last_dream,
        "first_started_at": state.first_started_at,
        "last_feed_at": state.last_feed_at,
        "last_school_settlement": state.last_school_settlement,
        "stats": state.stats, "diary_done": state.diary_done,
    }


def state_timeline_sample(state: LifeState) -> None:
    try:
        from life_state_flow.state_timeline import sample
        sample(state.snapshot())
    except Exception:
        pass


life_state = LifeState()
