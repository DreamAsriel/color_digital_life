"""统一产出 / 表达：文字分段、表情、TTS 语音、波形、平台与群聊表达配置。"""
from __future__ import annotations

import hashlib
import math
import urllib.parse
import wave

from global_base.config import config
from global_base.utils import file_io

from core_basic_capability import language_postproc


def _deep(a: dict, b: dict) -> dict:
    out = dict(a or {})
    for k, v in (b or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep(out[k], v)
        else:
            out[k] = v
    return out


def current() -> dict:
    out = {
        "expression": config.get("expression", {}),
        "tts": config.get("tts", {}),
        "output": config.get("output", {}),
    }
    try:
        from core_basic_capability import semantic_debounce
        out["semantic_models"] = semantic_debounce.semantic_models()
        out["debounce_status"] = semantic_debounce.status()
    except Exception:
        out["semantic_models"] = []
    try:
        from global_base.utils import llm_client
        vm = llm_client.pick_model("voice")
        out["voice_model"] = ({"name": vm.get("name", ""), "model": vm.get("model", ""),
                               "voice": vm.get("voice") or "alloy"} if vm else None)
    except Exception:
        out["voice_model"] = None
    return out


def _merge_text(expr: dict) -> None:
    """expression.text 与旧的 output 配置保持同步，保证对话链路立即生效。"""
    t = expr.get("text", {}) or {}
    out = config.get("output", {}) or {}
    mapping = {
        "split_sentences": "split_sentences",
        "sentence_delay_ms": "sentence_delay_ms",
        "max_chars_per_message": "max_chars_per_message",
        "typing_simulation": "typing_simulation",
        "paragraph_gap": "paragraph_gap",
    }
    for src, dst in mapping.items():
        if src in t:
            out[dst] = t[src]
    emo = expr.get("emoji", {}) or {}
    if "enabled" in emo:
        out["emoji_enabled"] = emo["enabled"]
    if "threshold" in emo:
        out["emoji_threshold"] = emo["threshold"]
    if "max_per_message" in emo:
        out["emoji_max_per_message"] = emo["max_per_message"]
    config.set("output", out)


def update(payload: dict) -> dict:
    action = payload.get("action", "save")
    if action == "save":
        patch = payload.get("config") or {}
        expr = _deep(config.get("expression", {}) or {}, patch.get("expression") or {})
        config.set("expression", expr)
        if patch.get("tts"):
            tts = _deep(config.get("tts", {}) or {}, patch["tts"])
            config.set("tts", tts)
        _merge_text(expr)
        return {"ok": True, **current()}
    if action == "preview":
        text = payload.get("text", "")
        expr = config.get("expression", {}) or {}
        t = expr.get("text", {}) or {}
        emo_cfg = expr.get("emoji", {}) or {}
        emo = payload.get("emotion", "平静")
        chunks = language_postproc.split_output(text, {
            "split_sentences": t.get("split_sentences", True),
            "max_chars_per_message": t.get("max_chars_per_message", 120),
        })
        emoji = language_postproc.pick_emoji(emo, float(payload.get("intensity", 0.8)), {
            "emoji_enabled": emo_cfg.get("enabled", True),
            "emoji_threshold": emo_cfg.get("threshold", 0.62),
        })
        return {"ok": True, **current(),
                "preview": {"chunks": chunks, "emoji": emoji,
                            "delay_ms": t.get("sentence_delay_ms", 550),
                            "tts_url": "/api/tts?text=" + urllib.parse.quote((chunks[0] if chunks else text)[:120]),
                            "peaks": peaks(text[:120])}}
    if action == "tts_test":
        text = payload.get("text", "今晚的风很轻，我把这句话读给你听。")
        res = synthesize(text)
        payload = {"n": 64}
        return {"ok": bool(res.get("ok")), "tts": res, "peaks": peaks(text)}
    if action == "debounce_test":
        try:
            from core_basic_capability import semantic_debounce
            text = payload.get("text", "")
            provider = payload.get("provider") or None
            result = semantic_debounce.test_input(text, provider)
            return {"ok": True, "test": result,
                    "semantic_models": semantic_debounce.semantic_models()}
        except Exception as exc:
            return {"ok": False, "error": str(exc)[:240]}
    if action == "debounce_status":
        try:
            from core_basic_capability import semantic_debounce
            return {"ok": True, "status": semantic_debounce.status()}
        except Exception as exc:
            return {"ok": False, "error": str(exc)[:240]}
    return {"ok": False, "error": "未知操作"}


def _remote_voice(text: str, model: dict) -> dict:
    """使用「模型 → 语音」里配置的 OpenAI 兼容 /audio/speech 合成。"""
    from global_base.observability.logger_core import log
    from global_base.utils import llm_client
    try:
        audio = llm_client.speech(model, text[:600], speed=float(config.get("tts.rate", 1.0)))
        if not audio:
            raise RuntimeError("语音接口返回空音频")
        cache_dir = file_io.ROOT / "data" / "cache" / "tts"
        file_io.ensure_dir(cache_dir)
        key = hashlib.sha1((text + "|" + str(model.get("id", "")) + "|" + str(model.get("voice", "")) + "|" +
                            str(config.get("tts.rate", 1.0))).encode("utf-8")).hexdigest()[:16]
        path = cache_dir / f"voice_{key}.wav"
        path.write_bytes(audio)
        duration = 0.0
        try:
            with wave.open(str(path), "rb") as w:
                duration = round(w.getnframes() / float(w.getframerate() or 1), 2)
        except Exception:
            pass
        return {"ok": True, "path": str(path), "voice": model.get("voice") or "alloy",
                "duration": duration, "cached": False, "engine": "voice-model",
                "model": model.get("name") or model.get("model") or ""}
    except Exception as exc:
        log.warning("语音模型调用失败，降级系统 SAPI", {"err": repr(exc)[:160]})
        return {"ok": False, "error": str(exc)[:160]}


def synthesize(text: str) -> dict:
    voice_model = None
    try:
        from global_base.utils import llm_client
        voice_model = llm_client.pick_model("voice")
    except Exception:
        voice_model = None
    if voice_model:
        remote = _remote_voice(text, voice_model)
        if remote.get("ok"):
            return remote
    try:
        from core_basic_capability.speech_tts.tts_engine import TTSEngine
        engine = TTSEngine()
        result = engine.synthesize(text, voice=config.get("tts.voice", ""),
                                   rate=float(config.get("tts.rate", 1.0)),
                                   volume=float(config.get("tts.volume", 0.9)))
    except Exception as exc:
        return {"ok": False, "error": f"语音引擎不可用：{str(exc)[:120]}"}
    if result.get("ok"):
        return result
    raw = str(result.get("error") or "")
    raw = raw.split("#< CLIXML")[-1].replace("\r", " ").replace("\n", " ").strip()
    if "系统上未安装语音" in raw or "no voices" in raw.lower():
        raw = "系统语音合成不可用（未安装可用的 SAPI 音色）"
    return {"ok": False, "error": raw[:160]}


def peaks(text: str, n: int = 64) -> dict:
    """朗读波形：有 TTS 音频就按真实 PCM 计算，没有就返回可用的模拟波形（标注 simulated）。"""
    res = synthesize(text)
    path = res.get("path") if res.get("ok") else ""
    if path:
        try:
            with wave.open(path, "rb") as w:
                frames = w.readframes(w.getnframes())
                width = w.getsampwidth() or 2
                channels = w.getnchannels() or 1
                total = len(frames) // max(1, width * channels)
                bucket = max(1, total // n)
                values = []
                import array
                arr = array.array("h")
                arr.frombytes(frames[: len(frames) - len(frames) % (2 * channels)])
                if channels > 1:
                    arr = arr[::channels]
                for i in range(n):
                    chunk = arr[i * bucket:(i + 1) * bucket]
                    if not chunk:
                        values.append(0.05)
                        continue
                    rms = math.sqrt(sum(v * v for v in chunk) / len(chunk)) / 32768.0
                    values.append(round(min(1.0, rms * 3.2), 3))
                top = max(values) or 1.0
                return {"ok": True, "simulated": False, "peaks": [round(v / top, 3) for v in values],
                        "duration": round(total / (w.getframerate() or 1), 2), "tts_ok": True}
        except Exception:
            pass
    # 模拟波形：由文本哈希决定，稳定且随文本变化
    seed = int(hashlib.md5((text or "color").encode("utf-8")).hexdigest()[:8], 16)
    return {"ok": True, "simulated": True, "peaks": _pseudo(seed, n), "duration": 0.0,
            "tts_ok": bool(res.get("ok")), "tts_error": res.get("error", "")[:120]}


def _pseudo(seed: int, n: int) -> list[float]:
    out = []
    for i in range(n):
        v = 0.25 + 0.55 * abs(math.sin((seed % 97 + i * 1.7) * 0.5)) * (0.6 + 0.4 * abs(math.sin(i * 0.9)))
        out.append(round(min(1.0, v), 3))
    return out


def voices() -> list[dict]:
    try:
        from core_basic_capability.speech_tts.tts_engine import TTSEngine
        return TTSEngine().list_voices()
    except Exception:
        return []


def register(api):
    api.add("GET", "/api/output", lambda body, query: {"ok": True, **current()})
    api.add("POST", "/api/output", lambda body, query: update(body))
    api.add("GET", "/api/expression", lambda body, query: {"ok": True, **current()})
    api.add("POST", "/api/expression", lambda body, query: update(body))
    def debounce_get(body, query):
        from core_basic_capability import semantic_debounce
        return {"ok": True, **semantic_debounce.status()}
    def debounce_post(body, query):
        action = body.get("action", "test")
        if action == "test":
            from core_basic_capability import semantic_debounce
            result = semantic_debounce.test_input(body.get("text", ""), body.get("provider") or None)
            return {"ok": True, "test": result}
        if action == "status":
            from core_basic_capability import semantic_debounce
            return {"ok": True, **semantic_debounce.status()}
        return {"ok": False, "error": "未知操作"}
    api.add("GET", "/api/expression/debounce", debounce_get)
    api.add("POST", "/api/expression/debounce", debounce_post)
    api.add("GET", "/api/tts/peaks", lambda body, query: {"ok": True, **peaks(
        query.get("text", "今晚的风很轻。"), int(query.get("n", 64)))})
    api.add("GET", "/api/tts/voices", lambda body, query: {"ok": True, "voices": voices()})
