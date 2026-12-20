"""全局配置：默认配置、极简 YAML 读写、热更新校验。"""
from __future__ import annotations

import copy
import os
import re
import threading
from pathlib import Path

from .utils import file_io

ROOT = file_io.ROOT
SETTINGS_PATH = ROOT / "global_base" / "settings.yaml"
_LOCK = threading.RLock()

DEFAULTS: dict = {
    "project": {
        "name": "color_digital_life",
        "display_name": "Color 数字生命",
        "version": "1.0.0",
        "build": "2026.12",
    },
    "web": {"host": "127.0.0.1", "port": 8765, "open_browser": True, "theme": "deep-space"},
    "auth": {"username": "admin", "password_hash": "", "session_hours": 72, "allow_remember": True},
    "llm": {"timeout": 35, "retries": 2, "fallback_local": True, "max_context_memories": 8},
    "models": {
        "chat": [],
        "voice": [],
        "image": [],
        "semantic": [],
        "embedding": [],
        "rerank": [],
    },
    "life": {
        "tick_seconds": 5,
        "energy": 80.0,
        "hunger": 25.0,
        "mood": 0.55,
        "energy_decay_per_hour": 4.2,
        "hunger_gain_per_day": 50.0,
        "sleep_recovery_per_hour": 12.0,
        "nap_min_minutes": 30,
        "nap_max_minutes": 120,
        "sleep": {
            "sleep_time": "23:30",
            "wake_time": "07:00",
            "jitter_minutes": 45,
            "night_start": "20:00",
            "night_end": "05:00",
            "day_fatigue_energy": 35,
            "night_sleep_energy": 20,
            "nap_idle_minutes": 10,
        },
        "dream": {"night_probability": 0.55, "nap_probability": 0.20, "nightmare_floor": 0.02, "wake_dream_energy_penalty": 15, "night_wake_penalty": 25, "notify_probability": 0.20, "good_dream_probability": 0.45},
        "diary": {"enabled": True, "time": "23:00", "min_words": 200, "max_words": 600},
        "think": {"interval_minutes": 12, "energy_threshold": 35, "max_records": 200},
        "offline": {"ignore_minutes": 10, "simulate_sleep": True},
    },
    "personality": {"active": "personality", "personas": ["personality", "aurora"]},
    "memory": {"recall_limit": 8, "decay_half_life_days": 21, "min_weight": 0.05, "auto_extract": True, "isolation_default": "private"},
    "learning": {"auto_store": False, "mastery_decay_days": 45, "max_items": 500},
    "output": {
        "split_sentences": True,
        "sentence_delay_ms": 550,
        "max_chars_per_message": 120,
        "emoji_enabled": True,
        "emoji_threshold": 0.62,
        "emoji_max_per_message": 2,
        "typing_simulation": True,
        "paragraph_gap": 1,
        "private": {"enabled": True, "delay_ms": 550},
        "group": {"enabled": True, "delay_ms": 900},
    },
    "tts": {"enabled": True, "engine": "sapi", "voice": "", "rate": 1.0, "pitch": 1.0, "volume": 0.9, "cache": True, "max_cache_mb": 200},
    "expression": {
        "debounce": {
            "enabled": False, "strategy": "local", "window_seconds": 3.0,
            "min_gap": 1.5, "max_wait": 5.5, "provider": "",
            "content_debounce": True, "similarity_debounce": True,
            "similarity_threshold": 0.82,
            "granularity": "user", "cooldown_seconds": 0.0,
            "whitelist_enabled": False, "whitelist": [], "command_windows": {},
            "admin_bypass": True, "context_turns": 5,
        },
        "text": {
            "split_sentences": True, "sentence_delay_ms": 550, "max_chars_per_message": 120,
            "typing_simulation": True, "typing_speed": 12, "paragraph_gap": 1,
            "quote_reply": True, "punctuation": "normal", "strip_markdown": True,
            "catchphrases": [], "forbidden_words": [], "prefix": "", "suffix": "",
        },
        "voice": {"enabled": True, "send_with_text": False, "leading_silence": 0.15, "waveform": True},
        "emoji": {"enabled": True, "threshold": 0.62, "max_per_message": 2, "mode": "auto", "mapping": {}},
        "platform": {"reply_quote": True, "mention_user": True, "send_image": True, "send_voice": False,
                     "auto_comment": False, "typing_indicator": True},
        "group": {"enabled": True, "reply_probability": 0.35, "at_probability": 0.5,
                  "max_replies_per_minute": 6, "quiet_hours": [], "listen_only": False},
    },
    "acl": {
        "enabled": True, "whitelist_enabled": False, "whitelist": [], "blacklist": [],
        "admins": [], "admin_bypass": True, "log_blocked": True,
        "admin_group_ignore": True, "admin_private_ignore": True,
    },
    "security": {"login_max_attempts": 5, "login_lock_minutes": 15, "local_only": True,
                 "audit_log": True, "confirm_danger": True, "session_hours": 72},
    "config_profiles": {"active": "default", "items": []},
    "cycle": {"enabled": False, "length_days": 28, "period_days": 5,
              "last_start": "", "ovulation_offset": 14, "note": ""},
    "proactive": {
        "enabled": True, "auto": True,
        "dnd_enabled": True, "dnd_start": "23:00", "dnd_end": "07:00",
        "timezone": "local",
        "contact_interval_minutes": 15, "post_chat_wait_minutes": 15,
        "intensity": "自定义",
        "hourly_open": True,
        "weights": [
            0.22, 0.16, 0.12, 0.10, 0.10, 0.14, 0.28, 0.50,
            0.66, 0.72, 0.78, 0.92, 1.00, 0.94, 0.82, 0.74,
            0.78, 0.92, 1.00, 0.98, 0.88, 0.70, 0.48, 0.32,
        ],
        "greetings": {"enabled": True, "morning": "07:45-10:20",
                      "noon": "12:05-13:35", "evening": "18:30-21:30"},
        "last_contact": 0,
    },
    "relations": {
        "private": {"reply_probability": 0.9, "tone": "亲近自然", "proactive": True, "note": ""},
        "group": {"reply_probability": 0.35, "tone": "克制、看气氛", "proactive": False, "note": ""},
    },
    "env": {"scene": "home", "bind_state": True, "lock_daytime": False, "light": 0.7, "temperature": 0.5, "particles": 0.4, "weather": "clear", "time_scale": 1.0, "rotation_enabled": False, "layouts": {}, "model3d": True, "mall_event_auto": True, "mall_event_min_gap_min": 15, "mall_event_max_gap_min": 35},
    "identity": {"enabled": True, "auto_merge": True, "threshold": 0.62},
    "platforms": {
        "onebot": {"enabled": False, "ws_url": "", "token": "", "self_id": ""},
        "wechat": {"enabled": False, "gateway": "gewechat", "base_url": "", "token": "", "app_id": "", "wxid": ""},
        "douyin": {
            "enabled": False, "sign_service": "",
            "browse": {
                "windows": ["12:00-13:30", "19:00-22:30"], "per_session": 6, "daily_max": 30,
                "dwell_min": 8, "dwell_max": 25, "like_prob": 0.45, "comment_prob": 0.15,
                "comment_at_prob": 0.05, "aggressiveness": "适中",
                "action_interval_min": 40, "action_interval_max": 120,
            },
            "share": {"target": "douyin_private", "owner_id": "", "friend_ids": "", "qq_number": "", "wxid": "", "mode": "适中", "send_video": False},
        },
        "bilibili": {
            "enabled": False,
            "browse": {
                "windows": ["12:00-13:30", "19:00-22:30"], "per_session": 6, "daily_max": 30,
                "dwell_min": 8, "dwell_max": 25, "like_prob": 0.45, "comment_prob": 0.15,
                "comment_at_prob": 0.05, "coin_prob": 0.2, "aggressiveness": "适中",
                "action_interval_min": 40, "action_interval_max": 120,
            },
            "share": {"target": "qq", "owner_id": "", "friend_ids": "", "qq_number": "", "wxid": "", "mode": "适中", "send_video": False},
        },
    },
    "external": {
        "weather": {"enabled": False, "api": "https://devapi.qweather.com/v7/weather/now", "key": "", "city": "101010100", "interval_minutes": 30},
        "sensor": {"enabled": False, "source": "system", "interval_minutes": 5},
        "device": {"enabled": False, "name": "", "address": ""},
    },
    "creation": {
        "enabled": False,
        "provider": "", "api_url": "", "api_key": "", "model": "",
        "size": "1024x1024", "ratio": "1:1", "steps": 24, "count": 1,
        "style": "soft", "prompt_prefix": "", "negative_prompt": "",
        "private_enabled": True, "group_enabled": False,
        "allow_generate": True, "allow_publish": False,
        "active_creation": False, "active_start": "07:00", "active_end": "23:30",
        "energy_threshold": 35, "share_min_prob": 10, "share_max_prob": 90,
        "send_to_onebot": True, "image_model_id": "", "share_target_id": "",
        "proactive_interval_minutes": 180,
    },
    "economy": {"initial_coins": 30},
    "backup": {"enabled": True, "interval_hours": 6, "keep": 12},
    "monitor": {"sample_seconds": 3, "history_minutes": 120},
    "privacy": {"mask_secrets": True},
    "plugins": {"enabled": ["mood_echo"], "auto_reload": True},
}


def _deep_merge(base: dict, patch: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in (patch or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


# ------------------------- 极简 YAML -------------------------
def _dump_scalar(v) -> str:
    if v is None:
        return "null"
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return str(v)
    s = str(v)
    if s == "":
        return '""'
    if re.fullmatch(r"[A-Za-z0-9_./:@\-]+", s) and not s.startswith(("-", "?", ":")):
        return s
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _dump(obj, indent: int = 0) -> list[str]:
    lines: list[str] = []
    pad = "  " * indent
    if isinstance(obj, dict):
        for k, v in obj.items():
            if isinstance(v, dict):
                if not v:
                    lines.append(f"{pad}{k}: {{}}")
                else:
                    lines.append(f"{pad}{k}:")
                    lines.extend(_dump(v, indent + 1))
            elif isinstance(v, list):
                if not v:
                    lines.append(f"{pad}{k}: []")
                else:
                    lines.append(f"{pad}{k}:")
                    for item in v:
                        if isinstance(item, dict):
                            first = True
                            for ik, iv in item.items():
                                prefix = f"{pad}  - " if first else f"{pad}    "
                                first = False
                                if isinstance(iv, (dict, list)):
                                    lines.append(f"{prefix}{ik}:")
                                    lines.extend(_dump(iv, indent + 2))
                                else:
                                    lines.append(f"{prefix}{ik}: {_dump_scalar(iv)}")
                        else:
                            lines.append(f"{pad}  - {_dump_scalar(item)}")
            else:
                lines.append(f"{pad}{k}: {_dump_scalar(v)}")
    return lines


def _strip_comment(line: str) -> str:
    out, quote = [], None
    for ch in line:
        if quote:
            out.append(ch)
            if ch == quote:
                quote = None
        elif ch in "\"'":
            quote = ch
            out.append(ch)
        elif ch == "#":
            break
        else:
            out.append(ch)
    return "".join(out).rstrip()


def _parse_scalar(s: str):
    s = s.strip()
    if s in ("null", "~", ""):
        return None
    if s in ("true", "false"):
        return s == "true"
    if s == "[]":
        return []
    if s == "{}":
        return {}
    if (s.startswith('"') and s.endswith('"')) or (s.startswith("'") and s.endswith("'")):
        body = s[1:-1]
        if s.startswith('"'):
            body = body.replace('\\"', '"').replace("\\\\", "\\")
        return body
    try:
        return int(s)
    except ValueError:
        pass
    try:
        return float(s)
    except ValueError:
        return s


def _scan(text: str) -> list[tuple[int, str]]:
    rows: list[tuple[int, str]] = []
    for raw in text.splitlines():
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        line = _strip_comment(raw.replace("\t", "  "))
        if not line.strip():
            continue
        rows.append((len(line) - len(line.lstrip(" ")), line.strip()))
    return rows


def parse_yaml(text: str) -> dict:
    rows = _scan(text)
    root: dict = {}
    stack: list[tuple[int, object]] = [(-1, root)]
    for idx, (indent, content) in enumerate(rows):
        while len(stack) > 1 and indent <= stack[-1][0]:
            stack.pop()
        parent = stack[-1][1]
        if content.startswith("- "):
            if not isinstance(parent, list):
                continue
            item = content[2:].strip()
            key = ""
            val = ""
            if ": " in item:
                key, val = item.split(": ", 1)
                key = key.strip()
            if key and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_\-]*", key):
                d = {key: _parse_scalar(val.strip())}
                parent.append(d)
                stack.append((indent, d))
            else:
                parent.append(_parse_scalar(item))
            continue
        if ":" not in content or not isinstance(parent, dict):
            continue
        key, val = content.split(":", 1)
        key, val = key.strip(), val.strip()
        if val != "":
            parent[key] = _parse_scalar(val)
            continue
        nxt = rows[idx + 1] if idx + 1 < len(rows) else None
        if nxt and nxt[0] > indent and nxt[1].startswith("- "):
            child: object = []
        else:
            child = {}
        parent[key] = child
        stack.append((indent, child))
    return root


def load(path: Path | None = None) -> dict:
    p = Path(path or SETTINGS_PATH)
    with _LOCK:
        if not p.exists():
            save(DEFAULTS, p)
            return copy.deepcopy(DEFAULTS)
        text = file_io.read_text(p)
    try:
        data = parse_yaml(text)
        if not isinstance(data, dict) or not data:
            raise ValueError("empty config")
        return _deep_merge(DEFAULTS, data)
    except Exception:
        broken = p.with_suffix(".broken.yaml")
        try:
            p.replace(broken)
        except OSError:
            pass
        save(DEFAULTS, p)
        return copy.deepcopy(DEFAULTS)


def save(data: dict, path: Path | None = None) -> None:
    p = Path(path or SETTINGS_PATH)
    text = "\n".join(_dump(data)) + "\n"
    file_io.write_text(p, text)


class Config:
    def __init__(self):
        self._data = load()
        self._mtime = self._stamp()

    def _stamp(self) -> float:
        try:
            return SETTINGS_PATH.stat().st_mtime
        except OSError:
            return 0.0

    @property
    def data(self) -> dict:
        self.maybe_reload()
        return self._data

    def get(self, path: str, default=None):
        node = self.data
        for part in path.split("."):
            if not isinstance(node, dict) or part not in node:
                return default
            node = node[part]
        return node

    def set(self, path: str, value) -> dict:
        parts = path.split(".")
        node = self._data
        for part in parts[:-1]:
            node = node.setdefault(part, {})
        node[parts[-1]] = value
        self.save()
        return self._data

    def update(self, patch: dict) -> dict:
        self._data = _deep_merge(self._data, patch or {})
        self.save()
        return self._data

    def save(self) -> None:
        with _LOCK:
            save(self._data)
            self._mtime = self._stamp()

    def maybe_reload(self) -> bool:
        stamp = self._stamp()
        if stamp != self._mtime:
            with _LOCK:
                self._data = load()
                self._mtime = self._stamp()
            return True
        return False


config = Config()
