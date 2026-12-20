"""语义防抖：在消息送入对话模型前合并连续输入。

工作方式：
- 至少收集 min_gap 秒（默认 1.5s），最长等待 max_wait 秒（默认 5.5s）；
- 本地策略达到 window_seconds（默认 3s）后直接释放；
- 语义策略在两次输入间隔达到 min_gap 后调用语义模型判断内容是否完整，
  is_finished=true 立即释放，false 则继续收集并在 max_wait 时强制释放；
- 重复度相似防抖会合并同一批中高度相似的重复输入；
- 防抖粒度支持按用户、按会话全局、按单指令；白名单可跳过防抖。
"""
from __future__ import annotations

import difflib
import json
import re
import threading
import time
import uuid
from dataclasses import dataclass, field

from global_base.config import config
from global_base.database.base_db import db
from global_base.observability.logger_core import log

_CFG_KEY = "expression.debounce"
_WORKER_INTERVAL = 0.1
_SEQ = 0
_LOCK = threading.RLock()
_BATCHES: dict[str, "_Batch"] = {}
_RECENT: list[dict] = []
_WORKER: threading.Thread | None = None
_INSTALLED = False

_TEMPLATE = (
    '你是输入完整性判定助手，请判断用户的这段聊天输入是否已经表述完毕，'
    '是完整可回复的语句：“{text}”。\n'
    '{history}'
    '只返回严格的 JSON 格式，不要任何额外解释，格式要求如下：'
    '{{"is_finished":true/false,"reason":"简短判定原因"}}'
)


def _num(value, default: float, lo: float, hi: float) -> float:
    try:
        return max(lo, min(hi, float(value)))
    except (TypeError, ValueError):
        return default


def cfg() -> dict:
    raw = config.get(_CFG_KEY, {}) or {}
    return {
        "enabled": bool(raw.get("enabled", False)),
        "strategy": raw.get("strategy", "local") if raw.get("strategy") in ("local", "semantic") else "local",
        "window_seconds": _num(raw.get("window_seconds", 3.0), 3.0, 1.5, 5.5),
        "min_gap": _num(raw.get("min_gap", 1.5), 1.5, 1.5, 5.5),
        "max_wait": _num(raw.get("max_wait", 5.5), 5.5, 1.5, 60.0),
        "provider": str(raw.get("provider") or "").strip(),
        "content_debounce": bool(raw.get("content_debounce", True)),
        "similarity_debounce": bool(raw.get("similarity_debounce", True)),
        "similarity_threshold": _num(raw.get("similarity_threshold", 0.82), 0.82, 0.1, 1.0),
        "granularity": raw.get("granularity", "user") if raw.get("granularity") in ("user", "session", "command") else "user",
        "whitelist_enabled": bool(raw.get("whitelist_enabled", False)),
        "whitelist": [str(x) for x in (raw.get("whitelist") or [])],
        "admin_bypass": bool(raw.get("admin_bypass", True)),
        "command_windows": raw.get("command_windows") or {},
        "context_turns": int(_num(raw.get("context_turns", 5), 5, 0, 20)),
    }


def _judge_model_groups() -> list[tuple[str, list[dict]]]:
    """语义判定需要能生成 JSON 的语义/聊天模型，不是向量嵌入模型。"""
    return [(kind, list(config.get(f"models.{kind}", []) or []))
            for kind in ("semantic", "language", "chat")]


def semantic_models() -> list[dict]:
    out = []
    for kind, models in _judge_model_groups():
        for m in models:
            if not (m.get("enabled", True) and m.get("base_url") and m.get("model")):
                continue
            out.append({"id": m.get("id", ""), "name": m.get("name", "未命名语义模型"),
                        "model": m.get("model", ""), "base_url": m.get("base_url", ""),
                        "source": kind,
                        "source_name": {"semantic": "语义模型", "language": "语言模型",
                                        "chat": "聊天模型"}.get(kind, kind)})
    return out


def resolve_model(provider: str | None = None) -> dict | None:
    want = str(provider if provider is not None else cfg().get("provider") or "").strip()
    groups = _judge_model_groups()
    if want:
        for kind, models in groups:
            for m in models:
                if (m.get("id") or "") == want or (m.get("name") or "") == want:
                    if m.get("enabled", True) and m.get("base_url") and m.get("model"):
                        return {**m, "kind": kind}
                    return None
        return None
    for kind, models in groups:
        for m in models:
            if m.get("enabled", True) and m.get("base_url") and m.get("model"):
                return {**m, "kind": kind}
    return None


def _extract_json(raw: str) -> dict | None:
    text = (raw or "").strip()
    if not text:
        return None
    # 去掉 ```json ... ``` 代码围栏以及模型在 JSON 前后的说明。
    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.S | re.I)
    candidates = [fenced.group(1)] if fenced else []
    for m in re.finditer(r"\{.*?\}", text, re.S):
        candidates.append(m.group(0))
    candidates.append(text)
    for item in candidates:
        try:
            data = json.loads(item)
        except Exception:
            continue
        if isinstance(data, dict) and "is_finished" in data:
            return data
    return None


def parse_verdict(raw: str) -> dict:
    data = _extract_json(raw)
    if not data:
        return {"ok": False, "is_finished": False, "reason": "语义模型未返回合法 JSON", "raw": raw[:800]}
    value = data.get("is_finished")
    if isinstance(value, str):
        value = value.strip().lower() in ("true", "1", "yes", "是")
    return {"ok": True, "is_finished": bool(value),
            "reason": str(data.get("reason") or "")[:200], "raw": raw[:800]}


def _history_text(turns: int) -> str:
    if turns <= 0:
        return ""
    try:
        rows = db.col("conversations").all()[-(turns * 2):]
    except Exception:
        rows = []
    lines = []
    for row in rows:
        role = "用户" if row.get("role") == "user" else "角色"
        text = str(row.get("text") or "").replace("\n", " ")[:240]
        if text:
            lines.append(f"{role}：{text}")
    return ("最近对话：\n" + "\n".join(lines) + "\n") if lines else ""


def build_prompt(text: str, turns: int | None = None) -> str:
    turns = cfg().get("context_turns", 5) if turns is None else turns
    return _TEMPLATE.format(text=(text or "")[:2000], history=_history_text(turns))


def call_semantic(text: str, provider: str | None = None) -> dict:
    """同步调用语义模型并解析结果；供判定与 WebUI 测试复用。"""
    model = resolve_model(provider)
    if not model:
        return {"ok": False, "is_finished": False, "reason": "未配置可用的语义模型",
                "raw": "", "model": ""}
    prompt = build_prompt(text, cfg().get("context_turns", 5))
    try:
        from global_base.utils import llm_client
        res = llm_client.chat(
            [{"role": "user", "content": prompt}],
            kind="debounce", model=model, temperature=0, max_tokens=160,
            meta={"kind": "debounce", "channel": "semantic_debounce", "user_id": "debounce"},
        )
        out = parse_verdict(res.get("text", ""))
        out["model"] = res.get("model") or model.get("name") or ""
        out["tokens"] = res.get("tokens")
        return out
    except Exception as exc:
        log.warning("语义防抖模型调用失败", {"err": repr(exc)[:200]})
        return {"ok": False, "is_finished": False, "reason": str(exc)[:200],
                "raw": "", "model": model.get("name") or ""}


def test_input(text: str, provider: str | None = None) -> dict:
    result = call_semantic(text, provider)
    result["prompt"] = build_prompt(text, cfg().get("context_turns", 5))
    return result


def _similar(a: str, b: str, threshold: float) -> bool:
    a, b = (a or "").strip(), (b or "").strip()
    if not a or not b:
        return False
    if a == b:
        return True
    return difflib.SequenceMatcher(None, a, b).ratio() >= threshold


_CMD_RE = re.compile(r"^(/[^\s]+|[#＃][^\s]+|[A-Za-z_][\w-]*)(?:\s|$)")


def _command_of(text: str) -> str:
    m = _CMD_RE.match((text or "").strip())
    return m.group(1) if m else ""


def _batch_key(text: str, user_id: str, channel: str, session_id: str, c: dict) -> str:
    user_id = str(user_id or "owner")
    session_id = str(session_id or "")
    gran = c["granularity"]
    if gran == "session":
        # 会话全局维度：同一私聊/群聊会话内的不同用户共享同一批次与同一冷却，
        # 不再把 user_id 拼进 key（未提供 session_id 时以频道作为会话边界）。
        return f"session|{channel}|{session_id or 'default'}"
    session_id = session_id or f"{channel}:{user_id}"
    if gran == "command":
        cmd = _command_of(text)
        if cmd:
            return f"command|{channel}|{session_id}|{cmd}"
        return f"user|{channel}|{user_id}"
    return f"user|{channel}|{user_id}"


def _is_whitelisted(user_id: str, c: dict, is_admin: bool = False) -> bool:
    uid = str(user_id or "")
    if not c["whitelist_enabled"]:
        return False
    if uid in c["whitelist"] or "owner" in c["whitelist"] and uid == "owner":
        return True
    admins = [str(x) for x in (config.get("acl.admins", []) or [])]
    if c["admin_bypass"] and (is_admin or uid == "owner" or uid in admins):
        return True
    return False


@dataclass
class _Batch:
    key: str
    id: str
    messages: list[str] = field(default_factory=list)
    waiters: list["_Waiter"] = field(default_factory=list)
    first_at: float = 0.0
    last_at: float = 0.0
    version: int = 0
    releasing: bool = False
    checking: bool = False
    check_version: int = 0
    checked_version: int = 0
    check_result: dict | None = None
    last_semantic: dict | None = None


@dataclass
class _Waiter:
    event: threading.Event = field(default_factory=threading.Event)
    owner: bool = False
    merged: str = ""
    messages: list[str] = field(default_factory=list)
    batch_id: str = ""
    duplicate: bool = False
    bypassed: bool = False


def _record(kind: str, detail: dict) -> None:
    global _RECENT
    with _LOCK:
        _RECENT.append({"at": time.time(), "kind": kind, **detail})
        if len(_RECENT) > 60:
            del _RECENT[:-60]
    try:
        cur = db.get_kv("debounce_state") or {}
        totals = dict(cur.get("totals") or {})
        totals[kind] = int(totals.get(kind, 0)) + 1
        cur.update({"total": int(cur.get("total", 0)) + 1, "last_at": time.time(),
                    "last": {"kind": kind, **detail}, "totals": totals})
        db.set_kv("debounce_state", cur)
    except Exception:
        pass


def _release(key: str, reason: str) -> None:
    with _LOCK:
        batch = _BATCHES.pop(key, None)
        if not batch or batch.releasing:
            return
        batch.releasing = True
        if not batch.waiters:
            return
        first = batch.waiters[0]
        first.owner = True
        merged = "\n".join(batch.messages)
        for w in batch.waiters:
            w.merged = merged
            w.messages = list(batch.messages)
            w.batch_id = batch.id
            w.event.set()
        last_text = batch.messages[-1] if batch.messages else ""
        _record("release", {"batch_id": batch.id, "reason": reason,
                            "messages": len(batch.messages), "waiters": len(batch.waiters),
                            "text": merged[:160]})
    log.debug("语义防抖释放", {"batch_id": batch.id, "reason": reason,
                              "messages": len(batch.messages)})


def _start_semantic_check(batch: _Batch, c: dict) -> None:
    batch.checking = True
    version = batch.version
    text = "\n".join(batch.messages)

    def _work() -> None:
        result = call_semantic(text)
        with _LOCK:
            cur = _BATCHES.get(batch.key)
            if cur is batch:
                cur.checking = False
                if cur.version == version:
                    cur.check_result = result
                    cur.check_version = version
                    cur.checked_version = version
                    cur.last_semantic = {**result, "checked_at": time.time()}
                    _record("semantic", {"batch_id": batch.id,
                                         "is_finished": result.get("is_finished"),
                                         "reason": result.get("reason", "")[:120],
                                         "model": result.get("model", "")})

    threading.Thread(target=_work, name="debounce-semantic", daemon=True).start()


def _worker_loop() -> None:
    while True:
        try:
            _tick()
        except Exception as exc:
            log.debug("语义防抖调度异常", {"err": repr(exc)[:160]})
        time.sleep(_WORKER_INTERVAL)


def _tick() -> None:
    now = time.time()
    c = cfg()
    with _LOCK:
        items = list(_BATCHES.items())
    for key, batch in items:
        if not batch.waiters:
            with _LOCK:
                if _BATCHES.get(key) is batch and not batch.waiters:
                    _BATCHES.pop(key, None)
            continue
        elapsed_last = now - batch.last_at
        elapsed_total = now - batch.first_at
        if elapsed_total >= c["max_wait"]:
            _release(key, "max_wait")
            continue
        if not c["enabled"]:
            _release(key, "disabled")
            continue
        command_window = _command_window(c, batch)
        if command_window is not None:
            if elapsed_last >= command_window:
                _release(key, "command_window")
            continue
        if elapsed_last < c["min_gap"]:
            continue
        if c["strategy"] == "semantic" and c["content_debounce"]:
            with _LOCK:
                if batch.check_result and batch.check_version == batch.version:
                    result = batch.check_result
                    if result.get("ok") and result.get("is_finished"):
                        _release(key, "semantic_finished")
                        continue
                if not batch.checking and batch.checked_version != batch.version:
                    _start_semantic_check(batch, c)
            continue
        window = c["window_seconds"]
        if elapsed_last >= window:
            _release(key, "window")


def _command_uses_local(batch: _Batch, c: dict) -> bool:
    """全局粒度中的单指令窗口也可以为语义策略提供独立的静默窗口。"""
    text = batch.messages[-1] if batch.messages else ""
    cmd = _command_of(text)
    return bool(cmd and cmd in (c.get("command_windows") or {}))


def _command_window(c: dict, batch: _Batch) -> float | None:
    cmd = _command_of(batch.messages[-1] if batch.messages else "")
    raw = (c.get("command_windows") or {}).get(cmd)
    if raw is None:
        return None
    try:
        return _num(raw, 3.0, 1.5, 5.5)
    except Exception:
        return None


def install() -> None:
    global _WORKER, _INSTALLED
    with _LOCK:
        if _INSTALLED:
            return
        _INSTALLED = True
    _WORKER = threading.Thread(target=_worker_loop, name="semantic-debounce", daemon=True)
    _WORKER.start()


def submit(text: str, user_id: str = "owner", channel: str = "private",
           session_id: str = "", is_admin: bool = False, now: float | None = None) -> dict:
    """提交一条消息并阻塞等待本批释放。

    返回 ``owner=True`` 的调用方负责把 ``text`` 送入对话模型；同批其它调用方
    返回 ``merged=True``，用于避免重复回复。
    """
    install()
    c = cfg()
    text = (text or "").strip()
    now = time.time() if now is None else float(now)
    if not c["enabled"] or not text:
        return {"owner": True, "merged": False, "bypassed": not c["enabled"],
                "text": text, "messages": [text] if text else [], "batch_id": "",
                "reason": "防抖关闭" if not c["enabled"] else "空消息"}
    if _is_whitelisted(user_id, c, is_admin):
        _record("bypass", {"reason": "whitelist", "user_id": str(user_id), "text": text[:120]})
        return {"owner": True, "merged": False, "bypassed": True, "text": text,
                "messages": [text], "batch_id": "", "reason": "命中防抖白名单"}
    key = _batch_key(text, str(user_id), str(channel), str(session_id), c)
    waiter = _Waiter()
    duplicate = False
    with _LOCK:
        batch = _BATCHES.get(key)
        if batch is None:
            batch = _Batch(key=key, id=uuid.uuid4().hex[:10], first_at=now, last_at=now)
            _BATCHES[key] = batch
        if c["similarity_debounce"]:
            threshold = c["similarity_threshold"]
            for old in batch.messages:
                if _similar(old, text, threshold):
                    duplicate = True
                    break
        if not duplicate:
            batch.messages.append(text)
            batch.version += 1
            batch.last_at = now
            batch.check_result = None
        batch.waiters.append(waiter)
        waiter.duplicate = duplicate
        if duplicate:
            waiter.merged = "\n".join(batch.messages)
            waiter.messages = list(batch.messages)
            waiter.batch_id = batch.id
            _record("duplicate", {"batch_id": batch.id, "user_id": str(user_id), "text": text[:120]})
        first_at, batch_id, max_wait = batch.first_at, batch.id, c["max_wait"]
    if duplicate:
        # 重复消息不单独触发回复，但要和同批一起结束；调用方拿到 merged=True。
        timeout = max(0.2, max_wait - (time.time() - first_at) + 1.5)
        waiter.event.wait(timeout=timeout)
        return {"owner": False, "merged": True, "duplicate": True, "bypassed": False,
                "text": waiter.merged or "\n".join(text.split("\n")),
                "messages": waiter.messages or [text], "batch_id": batch_id,
                "reason": "重复消息已合并"}
    timeout = max(0.2, max_wait - (time.time() - first_at) + 1.5)
    signaled = waiter.event.wait(timeout=timeout)
    if not signaled:
        _release(key, "wait_timeout")
        waiter.event.wait(timeout=0.5)
    return {"owner": bool(waiter.owner), "merged": not waiter.owner, "duplicate": False,
            "bypassed": False, "text": waiter.merged or text, "messages": waiter.messages or [text],
            "batch_id": waiter.batch_id or batch_id, "reason": "防抖释放"}


def status() -> dict:
    c = cfg()
    with _LOCK:
        pending = [{"key": b.key, "id": b.id, "messages": len(b.messages),
                    "waiters": len(b.waiters), "first_at": b.first_at, "last_at": b.last_at,
                    "last_semantic": b.last_semantic}
                   for b in _BATCHES.values() if b.waiters]
        recent = list(_RECENT[-20:])
    try:
        saved = db.get_kv("debounce_state") or {}
    except Exception:
        saved = {}
    return {"config": c, "pending": pending, "recent": recent,
            "total": int(saved.get("total", 0)), "totals": saved.get("totals") or {},
            "last": saved.get("last"), "semantic_models": semantic_models()}


__all__ = ["submit", "install", "status", "test_input", "call_semantic", "parse_verdict",
           "build_prompt", "semantic_models", "cfg"]
