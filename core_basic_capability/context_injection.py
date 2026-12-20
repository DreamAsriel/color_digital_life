"""AstrBot 风格上下文注入器：与生命周期钩子循环咬合。

每次调用聊天模型前：
  1. on_llm_request 钩子收集人格、生命状态、记忆、环境；
  2. 写入 [CDL_CONTEXT] 系统上下文；
  3. 记录一条可审计的上报轨迹。
模型返回后 on_llm_response 更新轨迹，并推进“对话存在”心跳，
使环境轮转在角色与用户聊天时不会切入商场。
"""
from __future__ import annotations

import json
import threading
import time
import uuid

from global_base.config import config
from global_base.database.base_db import db
from global_base.observability.logger_core import log

_INSTALLED = False
_LOCK = threading.RLock()
_CONTEXT_RE = None


def _clip(value, limit: int) -> str:
    text = str(value or "")
    return text if len(text) <= limit else text[:limit] + "…"


def _life_state() -> dict:
    try:
        from life_state_flow.energy_emotion_flow import life_state
        return life_state.snapshot()
    except Exception as exc:
        return {"energy": 0, "emotion": "未知", "sleeping": False, "error": repr(exc)[:120]}


def _environment() -> dict:
    try:
        from life_state_flow.virtual_env import env_sim
        env = env_sim.current()
        return {"scene": env.get("scene"), "scene_name": env.get("scene_name"),
                "weather": env.get("weather")}
    except Exception:
        return {}


def _persona(meta: dict) -> dict:
    try:
        from core_basic_capability import language_postproc
        pid = meta.get("persona_id") or language_postproc.active_persona_id()
        persona_text = meta.get("persona") or language_postproc.load_persona(pid if pid else None)
        card = meta.get("card") or language_postproc.card(pid if pid else None)
        name = ""
        if isinstance(card, dict):
            name = card.get("name") or card.get("nickname") or card.get("角色名") or ""
        return {"id": pid, "name": name or pid or "default",
                "persona": _clip(persona_text, 2600), "card": card if isinstance(card, dict) else {}}
    except Exception as exc:
        return {"id": meta.get("persona_id") or "default", "name": "default",
                "persona": "", "card": {}, "error": repr(exc)[:120]}


def _memories(meta: dict) -> list[dict]:
    if isinstance(meta.get("memories"), list):
        return meta["memories"][:8]
    query = str(meta.get("query") or "").strip()
    if not query:
        return []
    try:
        from core_basic_capability.memory_system import embedding_rerank
        rows = embedding_rerank.recall(query, meta.get("user_id") or "owner",
                                      int(config.get("memory.recall_limit", 6)))
        out = []
        for row in (rows or [])[:8]:
            memory = row.get("memory", row) if isinstance(row, dict) else {}
            out.append({"id": memory.get("id"), "text": memory.get("text", ""),
                        "score": row.get("score") if isinstance(row, dict) else None})
        return out
    except Exception as exc:
        log.debug("上下文注入记忆召回失败", {"err": repr(exc)[:160]})
        return []


def build_context(meta: dict | None = None) -> dict:
    meta = dict(meta or {})
    state = _life_state()
    persona = _persona(meta)
    memories = _memories(meta)
    env = _environment()
    now = time.time()
    return {
        "persona": persona,
        "state": state,
        "memories": memories,
        "memory": {"count": len(memories),
                   "items": [{"id": m.get("id"), "text": _clip(m.get("text", ""), 180),
                              "score": m.get("score")} for m in memories]},
        "environment": env,
        "time": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now)),
        "timestamp": now,
        "meta": {k: v for k, v in meta.items() if k not in ("memories", "persona", "card")},
    }


def render_context(context: dict) -> str:
    persona = context.get("persona", {})
    state = context.get("state", {})
    env = context.get("environment", {})
    memories = context.get("memories", [])
    card = persona.get("card") or {}
    lines = [
        "[CDL_CONTEXT]",
        f"人格：{persona.get('name', 'default')}（id={persona.get('id', 'default')}）",
    ]
    if card:
        lines.append("角色卡：" + _clip(json.dumps(card, ensure_ascii=False), 900))
    if persona.get("persona"):
        lines.append("人格设定：" + _clip(persona.get("persona"), 1800))
    lines.append(
        "生命状态：" + _clip(json.dumps({
            "精力": state.get("energy"), "上限": state.get("effective_energy_cap"),
            "分档": state.get("energy_zone"), "体力": state.get("physical_energy"),
            "心力": state.get("mental_energy"), "睡眠债": state.get("sleep_debt"),
            "心情值": state.get("mood_valence_100"), "控制感": state.get("control_100"),
            "关系温度": state.get("relationship_warmth_100"), "压力": state.get("stress_100"),
            "情绪": state.get("emotion"), "情绪强度": state.get("emotion_intensity"),
            "混合情绪": state.get("emotion_mixed"),
            "饥饿": state.get("hunger"), "饱食": state.get("satiety"),
            "睡眠": state.get("sleeping"), "睡眠类型": state.get("sleep_kind"),
            "valence": state.get("valence"), "arousal": state.get("arousal"),
        }, ensure_ascii=False), 900))
    lines.append("当前环境：" + _clip(json.dumps(env, ensure_ascii=False), 300))
    lines.append("当前时间：" + str(context.get("time", "")))
    if memories:
        lines.append("相关记忆：")
        for i, item in enumerate(memories, 1):
            m = item.get("memory", item) if isinstance(item, dict) else {}
            score = item.get("score") if isinstance(item, dict) else ""
            lines.append(f"{i}. {_clip(m.get('text', ''), 200)}" +
                         (f"（相关度 {float(score):.2f}）" if isinstance(score, (int, float)) else ""))
    else:
        lines.append("相关记忆：无")
    lines.append("[/CDL_CONTEXT]")
    return "\n".join(lines)


def _apply_to_messages(messages: list[dict], block: str) -> None:
    for msg in messages:
        if msg.get("role") == "system" and isinstance(msg.get("content"), str) and "[CDL_CONTEXT]" in msg["content"]:
            start = msg["content"].find("[CDL_CONTEXT]")
            end = msg["content"].find("[/CDL_CONTEXT]")
            if end != -1:
                msg["content"] = msg["content"][:start] + block + msg["content"][end + len("[/CDL_CONTEXT]"):]
            else:
                msg["content"] = msg["content"][:start] + block
            return
    messages.insert(0, {"role": "system", "content": block})


def _trace_record(context: dict, meta: dict, status: str, **extra) -> str:
    trace_id = meta.get("hook_trace_id") or uuid.uuid4().hex[:12]
    persona = context.get("persona", {})
    state = context.get("state", {})
    record = {
        "id": trace_id, "at": time.time(), "status": status,
        "kind": meta.get("kind", "chat"), "model": meta.get("model"),
        "persona_id": persona.get("id"), "persona_name": persona.get("name"),
        "energy": state.get("energy"), "emotion": state.get("emotion"),
        "sleeping": state.get("sleeping"), "memory_count": len(context.get("memories", [])),
        "memory_ids": [((m.get("memory") or {}).get("id") if isinstance(m.get("memory"), dict) else m.get("id"))
                       for m in context.get("memories", []) if isinstance(m, dict)],
        "environment": (context.get("environment") or {}).get("scene"),
    }
    record.update(extra)
    with _LOCK:
        state_kv = db.get_kv("llm_context_reports") or {}
        traces = list(state_kv.get("traces") or [])
        replaced = False
        for i, old in enumerate(traces):
            if old.get("id") == trace_id:
                traces[i] = record
                replaced = True
                break
        if not replaced:
            traces.append(record)
        state_kv = {"total": int(state_kv.get("total", 0)) + (0 if replaced else 1),
                    "last_at": time.time(), "last": record, "traces": traces[-40:]}
        db.set_kv("llm_context_reports", state_kv)
    return trace_id


def _mark_chat_presence(meta: dict) -> None:
    """只有真实用户聊天才刷新“正在聊天”心跳。

    语义防抖判定、自主思考、日记生成、模型连通性测试也会调用 llm_client.chat，
    它们同样经过上下文注入钩子并上报人格/状态/记忆，但不应当让环境轮转误以为
    用户正在聊天，从而阻塞商场环境切换。
    """
    kind = str(meta.get("kind") or "chat").lower()
    channel = str(meta.get("channel") or "")
    if kind not in ("chat", "private", "group", "web"):
        return
    if channel == "system":
        return
    try:
        now = time.time()
        db.set_kv("chat_presence", {"last_chat_at": now, "chat_active_until": now + 90,
                                    "channel": channel, "user_id": meta.get("user_id")})
    except Exception:
        pass


def on_llm_request(event) -> None:
    payload = event.payload
    meta = dict(payload.get("meta") or {})
    meta.setdefault("kind", payload.get("kind", "chat"))
    meta.setdefault("model", payload.get("model"))
    # 自主思考、日记等调用没有显式 query；用本次请求的用户文本召回相关记忆，
    # 保证每次聊天模型调用都上报「人格 + 状态 + 相关记忆」，而不只是人格和状态。
    if not meta.get("query"):
        fallback_query = str(payload.get("message_str") or payload.get("text") or "").strip()
        if not fallback_query:
            for msg in reversed(payload.get("messages") or []):
                if isinstance(msg, dict) and msg.get("role") == "user":
                    fallback_query = str(msg.get("content") or "").strip()
                    break
        if fallback_query:
            meta["query"] = fallback_query[:500]
    context = build_context(meta)
    block = render_context(context)
    messages = payload.get("messages")
    if not isinstance(messages, list):
        messages = []
    messages = [dict(m) if isinstance(m, dict) else {"role": "system", "content": str(m)} for m in messages]
    _apply_to_messages(messages, block)
    trace_id = _trace_record(context, meta, "request")
    meta["hook_trace_id"] = trace_id
    payload.update({"messages": messages, "meta": meta, "context": context,
                    "context_block": block, "reported": True, "hook_trace_id": trace_id})
    # 记录“正在与用户聊天”的心跳，供环境轮转判断。
    _mark_chat_presence(meta)
    log.debug("LLM 请求上下文已注入", {"persona": context["persona"].get("name"),
                                      "energy": context["state"].get("energy"),
                                      "memories": len(context.get("memories", []))})


def on_llm_response(event) -> None:
    payload = event.payload
    meta = dict(payload.get("meta") or {})
    context = payload.get("context") or build_context(meta)
    response = payload.get("response") or {}
    trace_id = payload.get("hook_trace_id") or meta.get("hook_trace_id")
    meta["hook_trace_id"] = trace_id
    _trace_record(context, meta, "response" if response.get("ok", True) else "error",
                  ok=bool(response.get("ok", True)), model=response.get("model") or meta.get("model"),
                  latency=response.get("latency"), error=response.get("error"))
    _mark_chat_presence(meta)


def on_message_received(event) -> None:
    # 与聊天心跳循环咬合：收到消息即标记聊天活跃；真实回复由 on_llm_response 继续刷新。
    try:
        now = time.time()
        db.set_kv("chat_presence", {"last_chat_at": now, "chat_active_until": now + 90})
    except Exception:
        pass


def install() -> None:
    global _INSTALLED
    if _INSTALLED:
        return
    _INSTALLED = True
    from global_base.lifecycle_hooks import hooks
    hooks.register("on_llm_request", on_llm_request, priority=90, source="context_injection")
    hooks.register("on_llm_response", on_llm_response, priority=70, source="context_injection")
    hooks.register("on_message_received", on_message_received, priority=60, source="context_injection")
    log.info("生命周期上下文注入器已安装")


def status() -> dict:
    reports = db.get_kv("llm_context_reports") or {}
    return {"installed": _INSTALLED, "total_reports": int(reports.get("total", 0)),
            "last_at": reports.get("last_at"), "last": reports.get("last"),
            "traces": (reports.get("traces") or [])[-20:]}


def before_chat(text: str, user_id: str = "owner", channel: str = "private",
                query: str | None = None, **extra) -> dict:
    """给非 llm_client 通道（例如请求前预览）收集上下文。"""
    return build_context({"query": query or text, "user_id": user_id, "channel": channel, **extra})
