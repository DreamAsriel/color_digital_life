"""统一模型调用封装：聊天 / 语音 / 图像 / 语义 / 嵌入 / 重排序，超时重试 + 本地兜底。"""
from __future__ import annotations

import hashlib
import json
import math
import re
import time
import urllib.error
import urllib.request

from ..config import config
from ..observability.logger_core import log
from ..observability.trace_metrics import metrics


class LLMError(RuntimeError):
    pass


def _headers(cfg: dict) -> dict:
    h = {"Content-Type": "application/json"}
    key = (cfg.get("api_key") or "").strip()
    if key:
        h["Authorization"] = f"Bearer {key}"
    return h


def _endpoint(cfg: dict) -> str:
    base = (cfg.get("base_url") or "").strip().rstrip("/")
    if not base:
        raise LLMError("未配置接口地址")
    if base.endswith("/chat/completions") or base.endswith("/embeddings") or base.endswith("/rerank"):
        return base
    return base + "/chat/completions"


def _model_name(cfg: dict) -> str:
    return (cfg.get("model") or cfg.get("name") or "").strip()


def pick_model(kind: str = "chat") -> dict | None:
    aliases = {
        "chat": ["chat"],
        "voice": ["voice"],
        "image": ["image"],
        "semantic": ["semantic"],
        "embedding": ["embedding"],
        "embed": ["embedding"],
        "rerank": ["rerank"],
    }.get(kind, [kind])
    for key in aliases:
        models = config.get(f"models.{key}", []) or []
        for m in models:
            if m.get("enabled", True) and m.get("base_url"):
                return m
    return None


def _request(url: str, payload: dict, cfg: dict, timeout: float | None = None) -> dict:
    timeout = timeout or float(config.get("llm.timeout", 35))
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=_headers(cfg), method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        body = resp.read().decode("utf-8", "replace")
    try:
        return json.loads(body)
    except json.JSONDecodeError as exc:
        raise LLMError(f"响应不是合法 JSON: {body[:200]}") from exc


def chat(messages: list[dict], kind: str = "chat", model: dict | None = None,
         temperature: float | None = None, max_tokens: int | None = None,
         meta: dict | None = None) -> dict:
    """调用兼容 OpenAI 协议的聊天接口。失败时抛出 LLMError，由上层决定是否本地兜底。

    每次真实聊天模型调用都会经过 on_llm_request / on_llm_response 生命周期钩子，
    上下文注入器借此上报角色人格、生命状态与相关记忆。
    """
    cfg = model or pick_model(kind)
    if not cfg:
        raise LLMError("未配置可用的聊天模型")
    url = _endpoint(cfg)
    hook_meta = dict(meta or {})
    hook_meta.setdefault("kind", kind)
    hook_meta.setdefault("model", cfg.get("name"))
    hook_meta.setdefault("channel", "system")
    messages = [dict(m) for m in (messages or [])]
    context_payload = None
    trace_id = None
    # 统一的 AstrBot 风格事件上下文字段，插件可直接从 event 读取。
    channel = str(hook_meta.get("channel") or "system")
    uid = str(hook_meta.get("user_id") or hook_meta.get("sender_id") or "owner")
    message_str = str(hook_meta.get("message_str") or hook_meta.get("query") or "")
    if not message_str:
        for m in reversed(messages):
            if m.get("role") == "user":
                message_str = str(m.get("content") or "")[:1000]
                break
    event_fields = {
        "message_str": message_str, "text": message_str,
        "user_id": uid, "sender_id": uid,
        "channel": channel, "session_id": str(hook_meta.get("session_id") or uid),
        "unified_msg_origin": f"{channel}:{uid}",
        "platform": "web" if channel == "web" else ("qq" if channel in ("private", "group") else "system"),
        "is_private": channel not in ("group", "system"), "is_group": channel == "group",
        "group_id": str(hook_meta.get("group_id") or ""),
    }
    try:
        from global_base.lifecycle_hooks import hooks
        hooks.ensure_builtins()
        request_payload = dict(event_fields)
        request_payload.update({
            "messages": messages, "meta": hook_meta, "kind": kind,
            "model": cfg.get("name"), "temperature": temperature,
            "max_tokens": max_tokens, "config": cfg,
        })
        # AstrBot 的 on_waiting_llm_request 在真正构造/提交请求前触发；复用同一 payload，
        # 使插件修改的 messages 能进入后续 on_llm_request 与最终模型请求。
        hooks.emit("on_waiting_llm_request", request_payload)
        request_event = hooks.emit("on_llm_request", request_payload)
        messages = request_event.payload.get("messages", messages)
        hook_meta = request_event.payload.get("meta", hook_meta)
        context_payload = request_event.payload.get("context")
        trace_id = request_event.payload.get("hook_trace_id")
    except Exception as exc:
        log.warning("LLM 请求钩子执行失败", {"err": repr(exc)[:160]})
    payload = {
        "model": _model_name(cfg),
        "messages": messages,
        "temperature": float(temperature if temperature is not None else cfg.get("temperature", 0.8)),
        "max_tokens": int(max_tokens or cfg.get("max_tokens", 900)),
        "stream": False,
    }
    retries = int(config.get("llm.retries", 2))
    last = None
    started = time.time()

    def _emit_response(result: dict) -> None:
        original_text = result.get("text", "")
        try:
            from global_base.lifecycle_hooks import hooks
            # completion_text 是 AstrBot 响应对象的官方字段名；text 是 Color 的字段名。
            wire_result = dict(result)
            wire_result["completion_text"] = original_text
            resp_event = hooks.emit("on_llm_response", {
                **event_fields,
                "meta": hook_meta, "response": wire_result, "kind": kind,
                "model": cfg.get("name"), "context": context_payload,
                "hook_trace_id": trace_id,
            })
            new_response = resp_event.payload.get("response")
            if isinstance(new_response, dict):
                candidate = new_response.get("text")
                completion = new_response.get("completion_text")
                if completion is not None and completion != original_text:
                    candidate = completion
                if candidate is not None and str(candidate) != original_text:
                    result["text"] = str(candidate).strip()
        except Exception as exc:
            log.warning("LLM 响应钩子执行失败", {"err": repr(exc)[:160]})

    for attempt in range(retries + 1):
        try:
            resp = _request(url, payload, cfg)
            text = (resp.get("choices") or [{}])[0].get("message", {}).get("content", "")
            usage = resp.get("usage") or {}
            tokens = int(usage.get("total_tokens") or max(1, len(text) // 2))
            latency = time.time() - started
            metrics.record(cfg.get("id", "chat"), cfg.get("name", "chat"), kind, tokens, latency, True)
            log.info("模型调用成功", {"model": cfg.get("name"), "latency": round(latency, 2), "tokens": tokens})
            result = {"text": text.strip(), "model": cfg.get("name"), "tokens": tokens,
                      "latency": round(latency, 3), "fallback": False, "ok": True}
            _emit_response(result)
            return result
        except Exception as exc:
            last = exc
            metrics.record(cfg.get("id", "chat"), cfg.get("name", "chat"), kind, 0, time.time() - started, False)
            log.warning("模型调用失败", {"model": cfg.get("name"), "attempt": attempt + 1, "err": repr(exc)[:200]})
            if attempt < retries:
                time.sleep(0.8 * (attempt + 1))
    _emit_response({"ok": False, "error": str(last), "model": cfg.get("name"),
                    "latency": round(time.time() - started, 3), "fallback": False})
    raise LLMError(str(last))


def local_embed(text: str, dim: int = 256) -> list[float]:
    """无外部依赖的本地语义近似：字符 n-gram 哈希向量。"""
    vec = [0.0] * dim
    text = (text or "").lower()
    grams = re.findall(r"[\u4e00-\u9fff]", text) + re.findall(r"[a-z0-9]+", text)
    grams += [text[i:i + 2] for i in range(len(text) - 1)]
    for g in grams:
        h = int(hashlib.md5(g.encode("utf-8")).hexdigest()[:8], 16)
        idx = h % dim
        vec[idx] += 1.0 if (h >> 8) % 2 else -1.0
    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [round(v / norm, 6) for v in vec]


def embed(texts: list[str]) -> list[list[float]]:
    if not texts:
        return []
    cfg = pick_model("embedding")
    if not cfg:
        return [local_embed(t) for t in texts]
    url = (cfg.get("base_url") or "").rstrip("/")
    if not url.endswith("/embeddings"):
        url += "/embeddings"
    try:
        resp = _request(url, {"model": _model_name(cfg), "input": texts}, cfg)
        data = resp.get("data") or []
        vectors = [d.get("embedding") for d in data]
        if len(vectors) != len(texts):
            raise LLMError("embedding 数量不匹配")
        metrics.record(cfg.get("id", "embedding"), cfg.get("name", "embedding"), "embedding",
                       len(texts) * 8, 0.05, True)
        return vectors
    except Exception as exc:
        log.warning("嵌入模型不可用，降级本地哈希向量", {"err": repr(exc)[:160]})
        return [local_embed(t) for t in texts]


def cosine(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a)) or 1.0
    nb = math.sqrt(sum(y * y for y in b)) or 1.0
    return dot / (na * nb)


def rerank(query: str, docs: list[str]) -> list[float]:
    if not docs:
        return []
    cfg = pick_model("rerank")
    if cfg:
        try:
            url = (cfg.get("base_url") or "").rstrip("/")
            if not url.endswith("/rerank"):
                url += "/rerank"
            resp = _request(url, {"model": _model_name(cfg), "query": query,
                                  "documents": docs, "top_n": len(docs)}, cfg)
            results = resp.get("results") or []
            scores = [0.0] * len(docs)
            for r in results:
                idx = int(r.get("index", 0))
                if 0 <= idx < len(scores):
                    scores[idx] = float(r.get("relevance_score", 0))
            metrics.record(cfg.get("id", "rerank"), cfg.get("name", "rerank"), "rerank", len(docs) * 4, 0.02, True)
            return scores
        except Exception as exc:
            log.warning("重排序模型不可用，降级本地相似度", {"err": repr(exc)[:160]})
    qv = local_embed(query)
    return [max(0.0, cosine(qv, local_embed(d))) for d in docs]


def speech(cfg: dict, text: str, voice: str | None = None, speed: float | None = None,
           response_format: str = "wav", timeout: float | None = None) -> bytes:
    """调用 OpenAI 兼容语音合成接口（POST /audio/speech），返回音频字节。"""
    base = (cfg.get("base_url") or "").strip().rstrip("/")
    if not base:
        raise LLMError("未配置接口地址")
    url = base if base.endswith("/audio/speech") else base + "/audio/speech"
    payload = {
        "model": _model_name(cfg),
        "input": text,
        "voice": voice or cfg.get("voice") or "alloy",
        "response_format": response_format,
    }
    if speed:
        payload["speed"] = round(float(speed), 2)
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=_headers(cfg), method="POST")
    with urllib.request.urlopen(req, timeout=timeout or float(config.get("llm.timeout", 35))) as resp:
        return resp.read()


def test_connection(cfg: dict) -> dict:
    started = time.time()
    kind = cfg.get("kind")
    try:
        if kind in ("embedding", "embed"):
            url = (cfg.get("base_url") or "").rstrip("/")
            if not url.endswith("/embeddings"):
                url += "/embeddings"
            _request(url, {"model": _model_name(cfg), "input": ["连通性测试"]}, cfg, timeout=15)
        elif kind == "rerank":
            url = (cfg.get("base_url") or "").rstrip("/")
            if not url.endswith("/rerank"):
                url += "/rerank"
            _request(url, {"model": _model_name(cfg), "query": "测试", "documents": ["测试文档"]}, cfg, timeout=15)
        elif kind == "voice":
            audio = speech(cfg, "你好，这是一次语音连接测试。", timeout=20)
            if not audio:
                raise LLMError("语音接口未返回音频")
        else:
            chat([{"role": "user", "content": "只回复 ok"}], model=cfg, max_tokens=8)
        return {"ok": True, "latency": round(time.time() - started, 3), "msg": "连接正常"}
    except Exception as exc:
        return {"ok": False, "latency": round(time.time() - started, 3), "msg": str(exc)[:200]}
