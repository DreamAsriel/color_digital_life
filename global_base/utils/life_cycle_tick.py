"""全局生命心跳：驱动整套闭环运转。"""
from __future__ import annotations

import threading
import time

from ..backup_recovery import maybe_auto_backup
from ..config import config
from ..observability.logger_core import log
from ..observability.trace_metrics import metrics

from life_state_flow import energy_emotion_flow
from life_state_flow.virtual_env import env_closed_loop, env_rotation, mall_activity


class LifeCycle:
    def __init__(self):
        self._thread: threading.Thread | None = None
        self._running = False
        self.started_at = 0.0
        self.ticks = 0
        self.last_tick = 0.0
        self._last_slow = 0.0
        self._last_env = 0.0
        self._last_think = 0.0
        self._last_diary = 0.0
        self._last_sweep = 0.0
        self._last_backup = 0.0
        self._last_save = 0.0
        self._last_monitor = 0.0
        self._last_external = 0.0
        self._last_proactive = 0.0
        self._last_browse = 0.0
        self._last_art = 0.0

    def start(self) -> None:
        if self._running:
            return
        self._running = True
        self.started_at = time.time()
        try:
            from global_base.lifecycle_hooks import hooks
            hooks.ensure_builtins()
        except Exception:
            pass
        try:
            from core_basic_capability import semantic_debounce
            semantic_debounce.install()
        except Exception:
            pass
        env_closed_loop.install()
        env_rotation.install()
        try:
            from core_basic_capability import art_creation
            art_creation.install()
        except Exception:
            pass
        try:
            from global_base.lifecycle_hooks import hooks
            # AstrBot 启动完成 / 平台加载完成两个生命周期事件，供插件按框架惯例接入。
            hooks.emit("on_astrbot_loaded", {"started_at": self.started_at})
            hooks.emit("on_platform_loaded", {"platform": "web", "started_at": self.started_at})
        except Exception:
            pass
        self._thread = threading.Thread(target=self._loop, name="life-tick", daemon=True)
        self._thread.start()
        log.info("生命心跳启动", {"interval": config.get("life.tick_seconds", 5)})

    def stop(self) -> None:
        self._running = False
        try:
            from global_base.lifecycle_hooks import hooks
            hooks.emit("on_stop", {"stopped_at": time.time()})
        except Exception:
            pass
        try:
            energy_emotion_flow.life_state.save()
        except Exception:
            pass
        log.info("生命心跳停止")

    def _loop(self) -> None:
        while self._running:
            interval = float(config.get("life.tick_seconds", 5))
            try:
                self.tick()
            except Exception as exc:
                log.exception("心跳异常", {"err": repr(exc)[:200]})
            time.sleep(max(1.0, interval))

    def tick(self) -> None:
        now = time.time()
        state = energy_emotion_flow.life_state
        state.tick()
        snap = state.snapshot()
        # 中度/极度饥饿：暂停浏览、自主创作、独处思考和日记等非核心任务，
        # 仍保留聊天、环境轮转、自动投喂和主动求投喂。
        hunger_pause = snap.get("hunger_state") in ("moderate", "starving")
        self.ticks += 1
        self.last_tick = now

        if now - self._last_monitor >= float(config.get("monitor.sample_seconds", 3)):
            self._last_monitor = now
            from ..monitor_maintain import monitor
            monitor.sample()

        if now - self._last_env >= 60:
            self._last_env = now
            try:
                env_rotation.tick(now)
            except Exception as exc:
                log.warning("环境轮转检查失败", {"err": repr(exc)[:160]})
            env_closed_loop.tick()
            try:
                mall_activity.tick(now)
            except Exception as exc:
                log.debug("商场事件检查失败", {"err": repr(exc)[:120]})

        if now - self._last_external >= 1800:
            self._last_external = now
            self._poll_external()

        if now - self._last_proactive >= 60:
            self._last_proactive = now
            try:
                from life_state_flow import proactive_contact
                proactive_contact.maybe_contact(snap)
            except Exception as exc:
                log.debug("主动联系检查失败", {"err": repr(exc)[:120]})

        if now - self._last_browse >= 60:
            self._last_browse = now
            if not hunger_pause:
                try:
                    from cross_platform_identity.third_platform import browse_engine
                    browse_engine.tick()
                except Exception as exc:
                    log.debug("浏览调度检查失败", {"err": repr(exc)[:120]})

        if now - self._last_art >= 60:
            self._last_art = now
            if not hunger_pause:
                try:
                    from core_basic_capability import art_creation
                    art_creation.tick(now)
                except Exception as exc:
                    log.debug("主动创作检查失败", {"err": repr(exc)[:120]})

        if now - self._last_think >= 60:
            self._last_think = now
            if not hunger_pause:
                self._maybe_think()

        if now - self._last_diary >= 60:
            self._last_diary = now
            if not hunger_pause:
                self._maybe_diary()

        if now - self._last_sweep >= 3600:
            self._last_sweep = now
            try:
                from core_basic_capability.memory_system import memory_lifecycle
                memory_lifecycle.sweep()
            except Exception:
                pass

        if now - self._last_backup >= 600:
            self._last_backup = now
            try:
                maybe_auto_backup()
            except Exception:
                pass

        if now - self._last_save >= 60:
            self._last_save = now
            state.save()

        try:
            from global_base.lifecycle_hooks import hooks
            hooks.emit("on_tick", {
                "state": state.snapshot(), "tick": self.ticks,
                "uptime": round(now - self.started_at, 1) if self.started_at else 0,
            }, include_plugins=True)
        except Exception:
            pass

    def _poll_external(self) -> None:
        try:
            from core_basic_capability import external_sensor
            cfg = config.get("external.weather", {}) or {}
            if cfg.get("enabled") and cfg.get("key"):
                external_sensor.fetch_weather()
            if (config.get("external.sensor", {}) or {}).get("enabled"):
                external_sensor.poll_sensors()
        except Exception as exc:
            log.warning("外部数据拉取失败", {"err": repr(exc)[:160]})

    def _maybe_think(self) -> None:
        from core_basic_capability.think_engine import think_threshold, think_output_ctrl
        state = energy_emotion_flow.life_state.snapshot()
        idle = time.time() - float(state.get("last_interaction", time.time()))
        ok, reason = think_threshold.should_think(state, idle)
        if ok:
            think_output_ctrl.think("idle", "独处时的自我思考")
        else:
            log.debug("暂不思考", {"reason": reason})

    def _maybe_diary(self) -> None:
        from life_state_flow.diary_system import diary_gen
        state = energy_emotion_flow.life_state.snapshot()
        if diary_gen.due(state):
            try:
                diary_gen.generate()
            except Exception as exc:
                log.error("日记生成失败", {"err": repr(exc)[:160]})

    def status(self) -> dict:
        return {
            "running": self._running,
            "ticks": self.ticks,
            "uptime": round(time.time() - self.started_at, 1) if self.started_at else 0,
            "last_tick": self.last_tick,
            "metrics": metrics.snapshot()["uptime"],
        }


lifecycle = LifeCycle()
