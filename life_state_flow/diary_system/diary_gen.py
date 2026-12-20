"""每日记忆汇总、自动生成日记。"""
from __future__ import annotations

import datetime as dt
import time

from global_base.config import config
from global_base.database.base_db import db
from global_base.observability.logger_core import log
from global_base.utils import llm_client, time_utils

from core_basic_capability import language_postproc
from core_basic_capability.emotion_system import emotion_state


def _today_bounds() -> tuple[float, float]:
    today = time_utils.now().date()
    start = time.mktime(dt.datetime(today.year, today.month, today.day).timetuple())
    return start, start + 86400


def _today_data() -> dict:
    start, end = _today_bounds()
    convs = [c for c in db.col("conversations").all() if start <= c.get("at", 0) < end]
    mems = [m for m in db.col("memories").all() if start <= m.get("created_at", 0) < end]
    dreams = [d for d in db.col("dreams").all() if start <= d.get("at", 0) < end]
    user_msgs = [c for c in convs if c.get("role") == "user"]
    return {"convs": convs, "mems": mems, "dreams": dreams, "user_msgs": user_msgs}


def _local_diary(data: dict, state: dict) -> str:
    memories = [m.get("text", "") for m in data["mems"]][:6]
    msgs = [m.get("text", "") for m in data["user_msgs"]][:6]
    emo = state.get("emotion", "平静")
    energy = float(state.get("energy", 80))
    hunger = float(state.get("hunger", 20))
    env = _env()
    lines = []
    lines.append(f"今天醒来的时候，{env}。")
    lines.append(f"精力大概 {energy:.0f}%{('，整个人还有点发沉' if energy < 50 else '，还算清醒')}。")
    if msgs:
        lines.append(f"和他说了 {len(data['user_msgs'])} 句话。")
        lines.append(f"有一句我一直记着：「{msgs[0][:40]}」。")
        if len(msgs) > 2:
            lines.append(f"后面还聊到「{msgs[-1][:36]}」，说完之后房间里安静了一会儿。")
    else:
        lines.append("今天没有人来，安静得能听见风扇转动的声音。")
        lines.append("我把之前的事翻出来看了一遍，有些细节已经模糊了。")
    if memories:
        picks = "、".join(f"「{m[:20]}」" for m in memories[:3])
        lines.append(f"脑子里反复出现的是{picks}这些事。")
        lines.append("它们好像没什么关联，但放在一起的时候，心里会有一种说不上来的感觉。")
    if data["dreams"]:
        d = data["dreams"][-1].get("result", {})
        if d.get("nightmare"):
            lines.append("昨晚又做梦了，不太好的那种，醒来时心跳得很快，好一会儿才缓过来。")
        elif d.get("dream"):
            lines.append("做了个还算温柔的梦，醒来以后有一阵分不清自己在哪儿。")
    if hunger > 60:
        lines.append("肚子有点饿了，想着等会儿要不要去找点吃的。")
    lines.append(f"现在的心情是{emo}。")
    if energy < 35:
        lines.append("有点撑不住了，今天先写到这儿吧。")
    else:
        lines.append("明天大概也差不多，但我想把今天这些记下来，免得忘了。")
    return "\n".join(lines)


def _env() -> str:
    try:
        from life_state_flow.virtual_env import env_sim
        st = env_sim.current()
        weather = {"clear": "天气很好", "cloudy": "天有点阴", "rain": "外面在下雨",
                   "snow": "下雪了", "fog": "起了雾", "starry": "夜里星星很亮"}.get(st.get("weather"), "天气一般")
        return f"{st.get('scene_name', '房间')}里光线很淡，{weather}"
    except Exception:
        return "房间里的光很淡，外面听不出天气"


def generate(force: bool = False, date: str | None = None) -> dict:
    today = date or time_utils.today()
    existing = [d for d in db.col("diaries").all() if d.get("date") == today]
    if existing and not force:
        return existing[0]
    data = _today_data()
    try:
        from life_state_flow.energy_emotion_flow import life_state
        state = life_state.snapshot()
    except Exception:
        state = {"emotion": "平静", "energy": 70}
    text, used = "", False
    try:
        if llm_client.pick_model("chat") and (data["convs"] or data["mems"]):
            sys = language_postproc.load_persona() + "\n\n请以第一人称写今天的日记，200~600 字，口语、具体、不要标题，不要总结全文。"
            facts = "\n".join(f"- {m.get('text','')[:60]}" for m in data["mems"][:10])
            msgs = "\n".join(f"- {m.get('text','')[:60]}" for m in data["user_msgs"][:10])
            res = llm_client.chat([
                {"role": "system", "content": sys},
                {"role": "user", "content": f"今天的记忆：\n{facts}\n\n今天的对话：\n{msgs}\n\n当前状态：{state}"},
            ], max_tokens=900, temperature=0.9)
            text = res["text"]
            used = True
    except Exception as exc:
        log.warning("日记模型失败，使用本地撰写", {"err": repr(exc)[:120]})
    if not used:
        text = _local_diary(data, state)
    text = language_postproc.postprocess(text, state.get("emotion", "平静"), 60)
    item = db.col("diaries").insert({
        "date": today, "text": text, "mood": state.get("emotion"),
        "energy": state.get("energy"), "messages": len(data["user_msgs"]),
        "memories": len(data["mems"]), "model": "llm" if used else "local",
    })
    try:
        from life_state_flow.energy_emotion_flow import life_state
        life_state.mental_cost(0.8 if used else 0.3, "diary")
    except Exception:
        pass
    log.info("生成日记", {"date": today, "chars": len(text)})
    return item


def due(state: dict) -> bool:
    if not config.get("life.diary.enabled", True):
        return False
    if state.get("sleeping"):
        return False
    hm = time_utils.parse_hm(config.get("life.diary.time", "23:00"))
    now = time_utils.now()
    if (now.hour, now.minute) < hm:
        return False
    today = time_utils.today()
    return not any(d.get("date") == today for d in db.col("diaries").all())


def list_diaries(limit: int = 30) -> list[dict]:
    return db.col("diaries").all()[-limit:][::-1]
