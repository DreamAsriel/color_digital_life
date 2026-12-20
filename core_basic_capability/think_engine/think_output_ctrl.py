"""无人交互时独立思考、思考内容管控。"""
from __future__ import annotations

import random
import time

from global_base.config import config
from global_base.database.base_db import db
from global_base.event_bus import bus
from global_base.events import EV_THINK
from global_base.observability.logger_core import log
from global_base.utils import llm_client

from core_basic_capability import language_postproc
from core_basic_capability.memory_system import embedding_rerank
from life_state_flow.energy_emotion_flow import life_state

THEMES = ["刚才那句话", "今天发生的事", "关于对方", "自己现在的状态", "某个很久以前的记忆"]


def _local_thought(state: dict, memory: dict | None) -> str:
    energy, emotion = state.get("energy", 80), state.get("emotion", "平静")
    if energy < 35:
        return random.choice(["有点撑不住了，等下要不要说一声呢。", "眼皮好重，先不想了。"])
    if memory:
        return f"又想起「{memory.get('text', '')[:24]}」，不知道为什么，这件事一直没过去。"
    return random.choice([
        "刚才那句话，我是不是说得太急了。",
        "不知道对方现在在做什么。",
        "如果一会儿他再问起，我该怎么回答。",
        f"现在心里是{emotion}的，说不上来为什么。",
        "好像有点饿了，但又不完全是想吃东西。",
    ])


def think(trigger: str = "idle", scenario: str = "") -> dict:
    state = life_state.snapshot()
    memories = embedding_rerank.recall(scenario or random.choice(THEMES), limit=3)
    chain = [
        {"step": "触发", "text": f"{trigger}：{scenario or '空闲自省'}", "ms": 1},
        {"step": "状态感知", "text": f"精力 {state['energy']:.0f}%、情绪 {state['emotion']}、饥饿 {state['hunger']:.0f}%", "ms": 2},
        {"step": "记忆检索", "text": f"想起 {len(memories)} 条相关记忆", "ms": 9},
    ]
    text = ""
    used_llm = False
    try:
        if llm_client.pick_model("chat"):
            sys = (language_postproc.load_persona() +
                   "\n\n你正在独处，没有和别人说话。写一段不超过 60 字的内心独白，不要解释，不要旁白。")
            mem = "\n".join(f"- {m['memory'].get('text','')}" for m in memories[:3])
            res = llm_client.chat([
                {"role": "system", "content": sys},
                {"role": "user", "content": f"当前状态：{state}。相关记忆：\n{mem}\n请写下你此刻的想法。"},
            ], max_tokens=160)
            text = res["text"]
            used_llm = True
            chain.append({"step": "思考生成", "text": f"模型 {res['model']} 生成，耗时 {res['latency']}s", "ms": int(res["latency"] * 1000)})
    except Exception as exc:
        log.warning("自主思考模型失败，使用本地思考", {"err": repr(exc)[:120]})
    if not used_llm:
        text = _local_thought(state, memories[0]["memory"] if memories else None)
        chain.append({"step": "思考生成", "text": "本地思考生成", "ms": 4})
    text = language_postproc.postprocess(text, state["emotion"], state["energy"])[:200]
    chain.append({"step": "思考收敛", "text": "抑制发散，保留一条可行动的想法", "ms": 2})

    record = db.col("thoughts").insert({
        "trigger": trigger, "scenario": scenario, "chain": chain, "thought": text,
        "decision": "", "duration_ms": sum(c["ms"] for c in chain), "created_at": time.time(),
        "settings": db.get_kv("think_settings") or {"depth": 2, "subconscious": True, "mode": "auto"},
    })
    _cap_records()
    bus.publish(EV_THINK, {"text": text, "trigger": trigger}, source="think_engine")
    log.info("自主思考", {"trigger": trigger, "text": text[:60]})
    # 思考对情绪产生微妙影响，并消耗心力（不再零成本）。
    life_state.mental_cost(1.0 if used_llm else 0.35, "think")
    life_state.shift_emotion(0.01 if "想" in text else -0.005, 0.01, "think")
    life_state.save()
    return record


def _cap_records() -> None:
    col = db.col("thoughts")
    items = col.all()
    cap = int(config.get("life.think.max_records", 200))
    if len(items) > cap:
        col.replace_all(items[-cap:])


def records(limit: int = 50) -> list[dict]:
    items = db.col("thoughts").all()
    return items[-limit:][::-1]


def settings(patch: dict | None = None) -> dict:
    current = db.get_kv("think_settings") or {"depth": 2, "subconscious": True, "mode": "auto"}
    if patch:
        current.update({k: v for k, v in patch.items() if k in current})
        db.set_kv("think_settings", current)
    return current
