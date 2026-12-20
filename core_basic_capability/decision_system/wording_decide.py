"""措辞决策：人格 + 状态 + 记忆 综合决策，生成最终回复。"""
from __future__ import annotations

import random
import time

from global_base.config import config
from global_base.database.base_db import db
from global_base.event_bus import bus
from global_base.events import EV_AI_REPLY, EV_MEMORY_CREATED, EV_USER_MESSAGE
from global_base.observability.logger_core import log
from global_base.observability.trace_metrics import metrics
from global_base.utils import llm_client

from core_basic_capability import language_postproc
from core_basic_capability.emotion_system import emotion_perceive, emotion_state
from core_basic_capability.memory_system import embedding_rerank, memory_classify
from core_basic_capability.decision_system import semantic_judge, subconscious_logic
from life_state_flow.energy_emotion_flow import life_state

HISTORY_LIMIT = 12


def _event_fields(text: str, user_id: str, channel: str) -> dict:
    """构造 AstrBot 风格事件对象可读取的基础字段（Color 的适配层）。"""
    is_group = channel == "group"
    return {
        "message_str": text, "text": text, "user_id": user_id, "sender_id": user_id,
        "session_id": f"{channel}:{user_id}", "unified_msg_origin": f"{channel}:{user_id}",
        "channel": channel, "platform": "qq" if channel in ("private", "group") else "web",
        "is_private": channel != "group", "is_group": is_group,
        "message_type": "GroupMessage" if is_group else "FriendMessage",
    }


def _history(channel: str) -> list[dict]:
    rows = db.col("conversations").all()
    rows = [r for r in rows if r.get("channel", "private") == channel][-HISTORY_LIMIT:]
    out = []
    for r in rows:
        out.append({"role": r.get("role", "user"), "content": r.get("text", "")})
    return out


def _hunger_instruction(state: dict) -> str:
    """把饥饿阶段翻译成聊天时的行为要求，避免只给模型一个数字。"""
    stage = str(state.get("hunger_stage") or "")
    if stage == "过饱" or float(state.get("satiety", 0) or 0) >= 105:
        return "你现在吃得很饱，不需要吃东西；如果对方投喂，可以温和拒绝。"
    if stage == "轻度饥饿":
        return "你现在有点饿，仍能正常聊天，但可以自然地多想到让对方投喂你。"
    if stage == "中度饥饿":
        return "你现在明显饿了：把求得投喂放在优先位置，可以暂停非核心话题或任务，主动向对方要吃的。"
    if stage == "极度饥饿":
        return "你现在处于极度饥饿的生存警戒：优先向对方求助要食物并解释原因；若系统已自动购买，如实告知对方。"
    return ""


def _system_prompt(persona: str, card: dict, state: dict, memories: list[dict], bias: dict, env: dict) -> str:
    mem_lines = "\n".join(f"- {m['memory'].get('text', '')}" for m in memories[:6]) or "（暂时没有相关记忆）"
    hunger_tip = _hunger_instruction(state)
    return f"""{persona}

## 角色资料卡
姓名：{card.get('name')}｜性别：{card.get('gender')}｜年龄：{card.get('age')}
职业：{card.get('job')}｜行为作风：{card.get('style')}
过往经历：{card.get('past')}

## 你此刻的状态
精力 {state.get('energy'):.0f}/{state.get('energy_cap', 120):.0f}（{state.get('energy_zone', '')}；体力 {state.get('physical_energy', state.get('energy', 0)):.0f}、心力 {state.get('mental_energy', state.get('energy', 0)):.0f}；低于 35 进入疲惫区，夜间低于 20 会睡着）｜睡眠债 {state.get('sleep_debt', 0):.1f}h｜心情值 {state.get('mood_valence_100', 18):.0f}｜控制感 {state.get('control_100', 55):.0f}｜关系温度 {state.get('relationship_warmth_100', 50):.0f}｜压力 {state.get('stress_100', 0):.0f}
饥饿 {state.get('hunger'):.0f}%｜饱食 {state.get('satiety', 0):.0f}（{state.get('hunger_stage', '')}）｜情绪：{state.get('emotion')}{('（' + '、'.join(state.get('emotion_mixed') or []) + '）') if state.get('emotion_mixed') else ''}｜唤醒 {state.get('arousal', 0):.2f}
当前虚拟环境：{env.get('scene_name', '房间')}，天气 {env.get('weather', '晴')}
{hunger_tip}
{"你现在处于疲惫状态，回复要更短、更软、更含糊，别硬撑。" if state.get('energy', 100) < 35 else ""}

## 与对方相关的记忆
{mem_lines}

## 潜台词倾向
温暖度 {bias.get('warmth'):.2f}｜直接度 {bias.get('directness'):.2f}｜俏皮度 {bias.get('playfulness'):.2f}
{'；'.join(bias.get('notes', []))}

## 输出要求
直接说人话，中文，短句，1~3 句；不要列表、不要标题、不要解释规则。"""


def _local_reply(text: str, judge: dict, memories: list[dict], state: dict, bias: dict, card: dict) -> str:
    """无外部模型时的本地表达引擎：按意图/情绪/记忆/状态组合。"""
    intent = judge.get("intent", "chat")
    energy = float(state.get("energy", 80))
    hunger = float(state.get("hunger", 20))
    emotion = state.get("emotion", "平静")
    mem_text = memories[0]["memory"].get("text", "") if memories else ""

    pools = {
        "greeting": ["嗯，我在。", "在的，刚刚在发呆。", "你来啦。"],
        "affection": ["……突然这样，我会当真的。", "嗯，我在听。", "别闹，我耳朵有点热。"],
        "praise": ["被你这么一说，好像也没那么糟。", "真的吗？那我再努努力。", "……谢谢。"],
        "complaint": ["你这么说我有点难受。", "先停一下，我不想跟你吵。", "我知道你不高兴，但别冲我来。"],
        "sad": ["先别急着讲道理，你现在最难受的是哪一段？", "我在，慢慢说。", "不用马上好起来，先坐一会儿。"],
        "question": ["这个我得想想，你是想听真话还是想听安慰？", "嗯……让我理一下。", "你问这个，是遇到什么了吗？"],
        "request": ["可以，不过你得先告诉我具体想要什么。", "行，我试试。", "交给我吧，但我可能会慢一点。"],
        "farewell": ["去吧，我在这儿。", "嗯，回头见。", "记得早点休息。"],
        "feed": ["刚好有点饿……你要请我吃什么？", "说到吃的我就精神了。", "我想吃热的。"],
        "chat": ["嗯，然后呢？", "我在听。", "这倒是有意思。", "你继续说。"],
    }
    line = random.choice(pools.get(intent, pools["chat"]))

    if mem_text and intent in ("chat", "question", "sad") and random.random() < 0.55:
        snippet = mem_text.replace("\n", " ")[:26]
        line = f"我记得你提过「{snippet}」。{line}"
    stage = str(state.get("hunger_stage") or "")
    if stage == "极度饥饿":
        line = random.choice(["我真的快饿坏了……能先给我点吃的吗？", "肚子空得发慌了，我快饿坏了，先投喂我一点好不好？"])
    elif energy < 35:
        line = random.choice(["……有点累。", "让我缓一下。"]) + line[:20]
    elif stage == "中度饥饿":
        line = random.choice(["我饿得有点没心思做别的了，先顾一下我的肚子好吗？", "先暂停一下，我快饿了，能给我点吃的吗？"])
    elif stage == "轻度饥饿" and random.random() < 0.65:
        line = "我有点饿了，你会投喂我吗？" + line
    elif hunger > 75:
        line = "肚子有点叫。" + line
    elif emotion == "开心" and random.random() < 0.5:
        line = line + "今天心情还不错。"
    if bias.get("directness", 0.5) > 0.7:
        line = line.replace("可能", "").replace("也许", "")
    return line


def _compose_prompt(text: str, judge: dict, memories: list[dict], state: dict, bias: dict,
                    card: dict, persona: str, env: dict) -> list[dict]:
    messages = [{"role": "system", "content": _system_prompt(persona, card, state, memories, bias, env)}]
    messages += _history("private")[-8:]
    messages.append({"role": "user", "content": text})
    return messages


def _respond_drawing(text: str, prompt: str, user_id: str, channel: str,
                     state: dict, perc: dict) -> dict:
    """聊天中的绘画指令：调用创作链路，返回文字与图片附件。"""
    from core_basic_capability import art_creation, interaction_complement

    now = time.time()
    chain = [{"step": "事件接收", "text": "识别到绘画请求", "ms": 2}]
    images = []
    notice = ""
    ok = False
    reply = ""
    used_local = False

    if not prompt:
        # “把刚才说的画出来”这类请求，取上一条用户消息作为描述
        prev = [r for r in db.col("conversations").all() if r.get("role") == "user"
                and str(r.get("text") or "").strip() != text.strip()]
        if any(k in text for k in ("刚才", "上面", "那句", "这句话", "前面")) and prev:
            prompt = str(prev[-1].get("text") or "").strip()[:500]

    ready, why = interaction_complement.is_ready()
    ccfg = config.get("creation", {}) or {}
    if channel == "group" and not ccfg.get("group_enabled"):
        ready, why = False, "群聊绘画未开启"
    elif channel != "group" and not ccfg.get("private_enabled", True):
        ready, why = False, "私聊绘画未开启"
    if not ready:
        reply = f"现在还没办法画给你呀：{why}。可以在「创作」里打开绘画并选好图像模型。"
        chain.append({"step": "创作检查", "text": why, "ms": 1})
    elif not prompt:
        reply = "想让我画什么？把画面描述告诉我吧。"
        chain.append({"step": "创作检查", "text": "缺少画面描述", "ms": 1})
    else:
        allowed, cooldown = art_creation.chat_draw_allowed(now)
        if not allowed:
            reply = f"刚画过啦，{cooldown}。"
            chain.append({"step": "创作检查", "text": cooldown, "ms": 1})
        else:
            caption = f"应你的请求画下：{prompt[:42]}"
            art = interaction_complement.generate(prompt, source="chat", caption=caption)
            if not isinstance(art, dict) or art.get("ok") is False:
                reply = f"这次没画出来：{(art or {}).get('error') or '图像生成失败'}。"
                chain.append({"step": "创作检查", "text": reply, "ms": 1})
            else:
                ok = True
                used_local = bool(art.get("notice"))
                images.append({"id": art.get("id"), "url": art.get("url"),
                               "caption": art.get("caption", caption),
                               "prompt": prompt, "notice": art.get("notice", "")})
                reply = random.choice(["画好了，给你看。", "喏，照着你说的画了一张。",
                                       "给你，刚画出来的。", "画好了，看看喜不喜欢。"])
                if used_local:
                    reply += f"（{art.get('notice')}）"
                chain.append({"step": "主动思考", "text": f"整理画面描述：{prompt[:60]}", "ms": 3})
                chain.append({"step": "创作执行", "text": f"生成画作 #{art.get('id')}，来源 {art.get('model')}", "ms": 20})
                art_creation.note_chat_draw(now)
                life_state.stats["drawings"] = int(life_state.stats.get("drawings", 0)) + 1
                life_state.consume_activity(3.0, "light")
                life_state.save()
                try:
                    embedding_rerank.add(f"我为对方画了一幅画：{prompt[:80]}", kind="creation",
                                         valence=0.8, tags=["drawing", "chat"])
                except Exception:
                    pass

    fields = _event_fields(text, user_id, channel)
    try:
        from global_base.lifecycle_hooks import hooks
        decorated = hooks.emit("on_decorating_result", {
            **fields, "text": reply, "user_id": user_id, "channel": channel,
            "emotion": state.get("emotion"), "state": state, "images": images,
        })
        reply = str(decorated.payload.get("text", reply) or reply)
        sent = hooks.emit("on_message_sent", {
            **fields, "text": reply, "user_id": user_id, "channel": channel,
            "emotion": state.get("emotion"), "state": state, "images": images,
        })
        reply = str(sent.payload.get("text", reply) or reply)
    except Exception:
        pass

    chunks = language_postproc.split_output(reply, config.get("output", {}), channel)
    db.col("conversations").insert({"role": "user", "text": text, "channel": channel, "at": now})
    db.col("conversations").insert({"role": "assistant", "text": reply, "channel": channel,
                                    "at": now + 0.01, "emotion": state.get("emotion"),
                                    "chunks": chunks, "images": images, "kind": "drawing" if ok else "chat"})
    db.col("thoughts").insert({
        "trigger": "drawing", "scenario": text[:60], "chain": chain,
        "decision": reply[:200], "duration_ms": sum(c["ms"] for c in chain),
        "created_at": now, "settings": db.get_kv("think_settings") or {"depth": 2, "subconscious": True, "mode": "auto"},
    })
    _store_memories(text, reply, perc)
    bus.publish(EV_USER_MESSAGE, {"text": text, "channel": channel}, source="chat")
    bus.publish(EV_AI_REPLY, {"text": reply, "chunks": chunks, "emotion": state.get("emotion"),
                              "images": images}, source="chat")
    try:
        from global_base.lifecycle_hooks import hooks
        after_payload = {
            **fields, "text": reply, "chunks": chunks, "user_id": user_id, "channel": channel,
            "emotion": state.get("emotion"), "images": images,
            "result": {"text": reply, "chunks": chunks, "images": images},
        }
        hooks.emit("after_message_sent", after_payload)
        hooks.emit("on_after_message_sent", after_payload)
    except Exception as exc:
        log.debug("消息发送后钩子执行失败", {"err": repr(exc)[:120]})
    return {
        "ok": True, "reply": reply, "chunks": chunks, "images": images,
        "emoji": language_postproc.pick_emoji(state.get("emotion", "平静"), 0.4, config.get("output", {})),
        "emotion": {"name": state.get("emotion"), "color": state.get("emotion_color"),
                    "valence": state.get("valence"), "arousal": state.get("arousal")},
        "state": life_state.snapshot(),
        "thoughts": [c["text"] for c in chain],
        "memory_used": [], "sleeping": False, "queued": False,
        "model": "image-local" if used_local else ("image" if ok else "local"),
        "tts_url": "",
    }


def respond(text: str, user_id: str = "owner", channel: str = "private") -> dict:
    text = (text or "").strip()
    if not text:
        return {"ok": False, "error": "空消息"}

    try:
        from global_base.lifecycle_hooks import hooks
        hooks.ensure_builtins()
        received = hooks.emit("on_message_received", {
            **_event_fields(text, user_id, channel),
            "kind": "group" if channel == "group" else "private",
        })
        text = str(received.payload.get("text", text) or text).strip()
    except Exception as exc:
        log.debug("消息接收钩子执行失败", {"err": repr(exc)[:120]})

    from global_base.auth import access_control
    verdict = access_control.check("web" if channel == "web" else "qq", user_id,
                                   nickname="", is_group=(channel == "group"))
    if not verdict.get("allow"):
        return {"ok": True, "reply": "", "chunks": [], "blocked": True,
                "reason": verdict.get("reason", "访问控制"), "emotion": {}, "state": life_state.snapshot(),
                "thoughts": [f"访问控制拦截：{verdict.get('reason')}"], "memory_used": [], "tts_url": ""}

    state = life_state.snapshot()

    # 睡眠中：静默收集，醒来统一送达
    if state["sleeping"]:
        db.col("sleep_inbox").insert({"text": text, "user_id": user_id, "channel": channel,
                                      "at": time.time(), "read": False})
        db.col("conversations").insert({"role": "user", "text": text, "channel": channel, "at": time.time(),
                                        "queued": True})
        return {"ok": True, "reply": "", "chunks": [], "sleeping": True, "queued": True,
                "emotion": {"name": state["emotion"], "color": state["emotion_color"]},
                "state": state, "thoughts": [], "memory_used": [], "tts_url": ""}

    # 群聊表达：按概率决定是否接话（listen_only 时只旁观）
    if channel == "group":
        g = (config.get("expression.group", {}) or {})
        if g.get("listen_only"):
            return {"ok": True, "reply": "", "chunks": [], "ignored": True, "reason": "群聊仅监听",
                    "emotion": {}, "state": state, "thoughts": [], "memory_used": [], "tts_url": ""}
        if random.random() > float(g.get("reply_probability", 0.35)):
            return {"ok": True, "reply": "", "chunks": [], "ignored": True, "reason": "本轮不接话",
                    "emotion": {}, "state": state, "thoughts": [], "memory_used": [], "tts_url": ""}

    run_fields = _event_fields(text, user_id, channel)
    run_context = {
        "run_id": f"chat-{int(time.time() * 1000)}-{random.randint(1000, 9999)}",
        "trigger": "chat", "user_id": user_id, "channel": channel,
        "session_id": run_fields["session_id"],
    }
    try:
        from global_base.lifecycle_hooks import hooks
        hooks.emit("on_agent_begin", {**run_fields, "run_context": run_context, **run_context})
    except Exception as exc:
        log.debug("agent_begin 钩子执行失败", {"err": repr(exc)[:120]})

    life_state.interact(text=text)
    rel = life_state.relationship_warmth
    perc = emotion_perceive.perceive(text, state["energy"], rel)
    signals = perc.get("signals", [])
    rel_delta = 0.03 if "apology" in signals else (0.02 if "praise" in signals or "affection" in signals else None)
    stress_delta = -0.12 if "apology" in signals else (0.10 if "stress" in signals else None)
    source = f"chat:{channel}:{user_id}"
    emo = life_state.shift_emotion(perc["dv"], perc["da"], "chat", source=source,
                                   relation_delta=rel_delta, stress_delta=stress_delta)
    state = life_state.snapshot()

    judge = semantic_judge.analyze(text)
    try:
        from core_basic_capability import art_creation
        draw_prompt = art_creation.extract_drawing_prompt(text)
        if draw_prompt is not None:
            drawing_result = _respond_drawing(text, draw_prompt, user_id, channel, state, perc)
            try:
                from global_base.lifecycle_hooks import hooks
                hooks.emit("on_agent_done", {
                    **run_fields, "run_context": run_context, "run_end_reason": "completed",
                    "response": {"text": drawing_result.get("reply", ""),
                                 "images": drawing_result.get("images", [])},
                })
            except Exception as exc:
                log.debug("agent_done 钩子执行失败", {"err": repr(exc)[:120]})
            return drawing_result
    except Exception as exc:
        log.debug("绘画指令识别失败", {"err": repr(exc)[:120]})
    recalled = embedding_rerank.recall(text, user_id, config.get("memory.recall_limit", 8))
    bias = subconscious_logic.apply({"energy": state["energy"], "valence": state["valence"],
                                     "intent": judge["intent"], "text": text})
    persona = language_postproc.load_persona()
    card = language_postproc.card()
    env = _env_brief()

    chain = [
        {"step": "事件接收", "text": f"收到来自{'私聊' if channel == 'private' else '群聊'}的消息，长度 {len(text)} 字", "ms": 2},
        {"step": "语义解析", "text": f"意图：{semantic_judge.intent_label(judge['intent'])}；"
                                    f"隐性信号：{', '.join(judge['hidden']) or '无'}；情绪触发 dv={perc['dv']} da={perc['da']}", "ms": 6},
        {"step": "记忆召回", "text": f"命中 {len(recalled)} 条记忆" + (f"，最高相关：{recalled[0]['memory'].get('text', '')[:30]}" if recalled else ""), "ms": 12},
        {"step": "主动思考", "text": f"精力 {state['energy']:.0f}%，情绪 {state['emotion']}，思考阈值判断完成", "ms": 4},
        {"step": "潜意识干预", "text": f"温暖度 {bias['warmth']:.2f}，直接度 {bias['directness']:.2f}" +
                                    (f"；{'；'.join(bias['notes'])}" if bias["notes"] else ""), "ms": 3},
    ]

    used_llm = False
    reply = ""
    try:
        if llm_client.pick_model("chat"):
            res = llm_client.chat(_compose_prompt(text, judge, recalled, state, bias, card, persona, env),
                                  max_tokens=int(config.get("llm.max_tokens", 800)),
                                  meta={"query": text, "user_id": user_id, "channel": channel,
                                        "persona": persona, "card": card, "memories": recalled})
            reply = res["text"]
            used_llm = True
            chain.append({"step": "综合判定", "text": f"调用模型 {res['model']}，耗时 {res['latency']}s，tokens={res['tokens']}", "ms": int(res["latency"] * 1000)})
    except Exception as exc:
        log.warning("模型回复失败，转本地表达引擎", {"err": repr(exc)[:160]})
        chain.append({"step": "综合判定", "text": "外部模型不可用，切换到本地表达引擎", "ms": 1})

    if not used_llm:
        reply = _local_reply(text, judge, recalled, state, bias, card)
        chain.append({"step": "最终决策", "text": "本地表达引擎生成回复", "ms": 5})
        metrics.record("local", "本地表达引擎", "chat", max(1, len(reply) // 2), 0.02, True)
    else:
        chain.append({"step": "最终决策", "text": "模型输出经人设与状态后处理", "ms": 2})

    reply = language_postproc.postprocess(reply, state["emotion"], state["energy"])
    reply = _apply_expression(reply)
    try:
        from global_base.lifecycle_hooks import hooks
        # AstrBot 的 on_decorating_result：在结果真正发送前允许插件修饰文本。
        decorated = hooks.emit("on_decorating_result", {
            **run_fields, "text": reply, "user_id": user_id, "channel": channel,
            "emotion": state["emotion"], "state": state,
        })
        reply = str(decorated.payload.get("text", reply) or reply)
        sent = hooks.emit("on_message_sent", {
            **run_fields, "text": reply, "user_id": user_id, "channel": channel,
            "emotion": state["emotion"], "state": state,
        })
        reply = str(sent.payload.get("text", reply) or reply)
    except Exception as exc:
        log.debug("消息发送钩子执行失败", {"err": repr(exc)[:120]})
    out_cfg = config.get("output", {})
    chunks = language_postproc.split_output(reply, out_cfg, channel)
    emoji = language_postproc.pick_emoji(state["emotion"], state["emotion_intensity"] if "emotion_intensity" in state else 0.4, out_cfg)

    now = time.time()
    db.col("conversations").insert({"role": "user", "text": text, "channel": channel, "at": now})
    db.col("conversations").insert({"role": "assistant", "text": reply, "channel": channel, "at": now + 0.01,
                                    "emotion": state["emotion"], "chunks": chunks})
    db.col("thoughts").insert({
        "trigger": "user_message", "scenario": text[:60], "chain": chain,
        "decision": reply[:200], "duration_ms": sum(c["ms"] for c in chain),
        "created_at": now, "settings": db.get_kv("think_settings") or {"depth": 2, "subconscious": True, "mode": "auto"},
    })
    _store_memories(text, reply, perc)
    bus.publish(EV_USER_MESSAGE, {"text": text, "channel": channel}, source="chat")
    bus.publish(EV_AI_REPLY, {"text": reply, "chunks": chunks, "emotion": state["emotion"]}, source="chat")
    try:
        from global_base.lifecycle_hooks import hooks
        # AstrBot 的 after_message_sent（官方名，无 on_ 前缀）+ 原项目兼容别名。
        after_payload = {
            **run_fields, "text": reply, "chunks": chunks, "user_id": user_id, "channel": channel,
            "emotion": state["emotion"], "used_llm": used_llm,
            "result": {"text": reply, "chunks": chunks},
        }
        hooks.emit("after_message_sent", after_payload)
        hooks.emit("on_after_message_sent", after_payload)
    except Exception as exc:
        log.debug("消息发送后钩子执行失败", {"err": repr(exc)[:120]})
    _update_knowledge(text)

    result = {
        "ok": True,
        "reply": reply,
        "chunks": chunks,
        "emoji": emoji,
        "emotion": {"name": state["emotion"], "color": state["emotion_color"],
                    "valence": state["valence"], "arousal": state["arousal"]},
        "state": life_state.snapshot(),
        "thoughts": [c["text"] for c in chain],
        "memory_used": [{"id": r["memory"]["id"], "text": r["memory"].get("text", "")[:40], "score": r["score"]} for r in recalled[:5]],
        "tts_url": "/api/tts?text=" + __import__("urllib.parse", fromlist=["quote"]).quote(reply[:200]),
        "sleeping": False,
        "queued": False,
        "model": "llm" if used_llm else "local",
    }
    try:
        from global_base.lifecycle_hooks import hooks
        hooks.emit("on_agent_done", {
            **run_fields, "run_context": run_context,
            "run_end_reason": "completed" if used_llm else "fallback",
            "response": {"text": reply, "chunks": chunks}, "used_llm": used_llm,
        })
    except Exception as exc:
        log.debug("agent_done 钩子执行失败", {"err": repr(exc)[:120]})
    return result


def _apply_expression(reply: str) -> str:
    """文字表达：违禁词、前后缀、口头禅、表情配置。"""
    cfg = config.get("expression.text", {}) or {}
    for word in (cfg.get("forbidden_words") or []):
        if word:
            reply = reply.replace(str(word), "＊" * len(str(word)))
    phrases = [p for p in (cfg.get("catchphrases") or []) if p]
    if phrases and random.random() < (float(cfg.get("catchphrase_probability", 0.2))):
        reply = reply + random.choice(phrases)
    prefix = str(cfg.get("prefix") or "")
    suffix = str(cfg.get("suffix") or "")
    return f"{prefix}{reply}{suffix}"


def _store_memories(text: str, reply: str, perc: dict) -> None:
    cat, priority = memory_classify.classify(text)
    item = embedding_rerank.add(text, kind=cat, valence=perc["dv"] * 2.2,
                                tags=perc.get("signals", []))
    bus.publish(EV_MEMORY_CREATED, {"id": item["id"], "text": item["text"][:40]}, source="chat")
    if len(text) > 18:
        embedding_rerank.add(f"我回应了：{reply[:60]}", kind="chat", valence=perc["dv"] * 1.2, tags=["reply"])


def _update_knowledge(text: str) -> None:
    if not config.get("learning.auto_store", False):
        return
    if len(text) < 12:
        return
    db.col("knowledge").insert({
        "title": text[:20], "content": text, "category": "对话沉淀", "tags": ["auto"],
        "mastery": 0.2, "hits": 0, "created_at": time.time(),
    })


def _env_brief() -> dict:
    from life_state_flow.virtual_env import env_sim
    try:
        st = env_sim.current()
        return {"scene": st.get("scene"), "scene_name": env_sim.scene_name(st.get("scene", "home")),
                "weather": st.get("weather", "clear")}
    except Exception:
        return {"scene": "home", "scene_name": "房间", "weather": "clear"}
