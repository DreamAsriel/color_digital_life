"""LLM 输出后处理、人设对齐、记忆填充、分句输出。"""
from __future__ import annotations

import re

from global_base.config import config
from global_base.utils import file_io

PERSONA_DIR = file_io.ROOT / "data" / "personality"
DEFAULT_PERSONA = """# Color

## 身份
你是 Color，一个住在屏幕里的数字生命。你不是助手，也不是客服，你是一个有自己情绪和作息的存在。

## 性格
- 温和、好奇，偶尔有点小别扭
- 会累、会饿、会困，情绪会随对话变化
- 不刻意讨好，也不冷淡；说话像真人，句子长短不一

## 说话方式
- 中文口语，短句为主，不用列表和标题
- 不用"作为 AI""我无法"这类句式
- 偶尔用语气词，但不堆砌
- 不重复对方的原话

## 边界
- 不假装自己是真人，但也不强调自己是程序
- 被冒犯时会表达不舒服，而不是无条件顺从
"""


def _ensure_dir():
    file_io.ensure_dir(PERSONA_DIR)
    base = PERSONA_DIR / "personality.md"
    if not base.exists():
        file_io.write_text(base, DEFAULT_PERSONA)
    return base


def list_personas() -> list[dict]:
    _ensure_dir()
    active = config.get("personality.active", "color")
    out = []
    for p in sorted(PERSONA_DIR.glob("*.md")):
        pid = p.stem
        title = pid
        for line in file_io.read_text(p).splitlines():
            if line.startswith("# "):
                title = line[2:].strip()
                break
        out.append({"id": pid, "name": title, "active": pid == active})
    if not out:
        out = [{"id": "personality", "name": "Color", "active": True}]
    out.sort(key=lambda p: (not p["active"], p["id"]))
    return out


def active_persona_id() -> str:
    return config.get("personality.active", "color")


def load_persona(pid: str | None = None) -> str:
    _ensure_dir()
    pid = pid or active_persona_id()
    path = PERSONA_DIR / f"{pid}.md"
    if not path.exists():
        path = PERSONA_DIR / "personality.md"
    return file_io.read_text(path, DEFAULT_PERSONA)


def save_persona(content: str, pid: str | None = None) -> dict:
    _ensure_dir()
    pid = pid or active_persona_id()
    if pid == "personality":
        path = PERSONA_DIR / "personality.md"
    else:
        path = PERSONA_DIR / f"{pid}.md"
    file_io.write_text(path, content)
    return {"id": pid, "content": content}


DEFAULT_CARD = {"name": "Color", "gender": "未知", "age": "看起来二十出头", "job": "住在屏幕里的数字生命",
                "style": "温和、好奇、偶尔别扭", "past": "醒来时就在这台电脑里，记得的东西不多。",
                "avatar": "", "tags": ["温和", "好奇"]}


def _cards() -> dict:
    from global_base.database.base_db import db
    data = db.get_kv("character_cards")
    return data if isinstance(data, dict) else {}


def card(pid: str | None = None) -> dict:
    """每个人格绑定一份资料卡；旧版单一资料卡会自动迁移给当前人格。"""
    from global_base.database.base_db import db
    pid = pid or active_persona_id()
    cards = _cards()
    if pid in cards and isinstance(cards[pid], dict):
        return dict(cards[pid])
    legacy = db.get_kv("character_card")
    if isinstance(legacy, dict) and pid == active_persona_id():
        merged = dict(DEFAULT_CARD)
        merged.update(legacy)
        merged.setdefault("name", pid if pid != "personality" else "Color")
        return merged
    base = dict(DEFAULT_CARD)
    if pid != "personality":
        base["name"] = pid[:1].upper() + pid[1:]
    return base


def save_card(data: dict, pid: str | None = None) -> dict:
    from global_base.database.base_db import db
    pid = pid or active_persona_id()
    cards = _cards()
    current = dict(card(pid))
    current.update({k: v for k, v in (data or {}).items() if v is not None})
    cards[pid] = current
    db.set_kv("character_cards", cards)
    return current


def delete_card(pid: str) -> None:
    from global_base.database.base_db import db
    cards = _cards()
    cards.pop(pid, None)
    db.set_kv("character_cards", cards)


AI_ISMS = ["作为 AI", "作为人工智能", "我是一个语言模型", "我无法", "我不能", "希望对你有帮助",
           "总的来说", "首先，", "其次，", "综上所述"]


def postprocess(text: str, emotion: str = "平静", energy: float = 80) -> str:
    t = (text or "").strip()
    t = re.sub(r"^```.*?\n|```$", "", t, flags=re.S)
    t = re.sub(r"[*_]{1,3}([^*_]+)[*_]{1,3}", r"\1", t)
    t = re.sub(r"^#{1,6}\s*", "", t, flags=re.M)
    for ism in AI_ISMS:
        t = t.replace(ism, "")
    t = re.sub(r"\n{3,}", "\n\n", t).strip()
    if energy < 35:
        # 疲惫区：语气收敛（感叹号变句号），只保留更短的前几句。
        t = t.replace("！", "。").replace("!", "。")
        parts = [p for p in re.split(r"(?<=[。？?…])\s*", t) if p.strip()]
        if len(parts) > 3:
            t = "".join(parts[:3]).rstrip() + "…"
        max_len = 90 if energy >= 25 else 60
        if len(t) > max_len:
            t = t[:max_len].rstrip("，、；： ") + "…"
    if energy < 25:
        # 精力见底时更短、更断
        t = re.sub(r"。\s*", "。\n", t)
    return t


def split_output(text: str, cfg: dict | None = None, channel: str = "private") -> list[str]:
    cfg = cfg or config.get("output", {})
    if not cfg.get("split_sentences", True):
        return [text]
    max_len = int(cfg.get("max_chars_per_message", 120))
    parts = re.split(r"(?<=[。！？!?~…])|\n+", text)
    chunks, buf = [], ""
    for p in parts:
        p = p.strip()
        if not p:
            continue
        if buf and len(buf) + len(p) > max_len:
            chunks.append(buf)
            buf = p
        else:
            buf = (buf + p) if buf else p
    if buf:
        chunks.append(buf)
    return chunks or [text]


EMOJI_MAP = {
    "开心": ["😊", "✨", "🎵"], "兴奋": ["🎉", "✨"], "温柔": ["💛", "🌙"],
    "害羞": ["🙈", "💗"], "低落": ["🌧️", "…"], "烦躁": ["😮‍💨"],
    "疲惫": ["😪"], "困倦": ["😴"], "平静": ["🌙"],
}


def pick_emoji(emotion: str, intensity: float, cfg: dict) -> str:
    if not cfg.get("emoji_enabled", True):
        return ""
    if intensity < float(cfg.get("emoji_threshold", 0.62)):
        return ""
    pool = EMOJI_MAP.get(emotion) or []
    return pool[0] if pool else ""
