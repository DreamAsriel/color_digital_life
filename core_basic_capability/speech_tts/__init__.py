"""语音合成（Windows SAPI）与音频播放。

对外主要接口::

    from core_basic_capability.speech_tts import TTSEngine, list_voices, play

    engine = TTSEngine()
    result = engine.synthesize("你好，我是 Color。")
    if result["ok"]:
        play(result["path"])
"""
from __future__ import annotations

from core_basic_capability.speech_tts.audio_play import (
    current as audio_current,
    is_available as audio_is_available,
    play,
    stop,
)
from core_basic_capability.speech_tts.tts_engine import (
    CACHE_DIR,
    ENGINE_NAME,
    MAX_TEXT_CHARS,
    TTSEngine,
    clean_text,
    get_engine,
    is_available,
    list_voices,
    synthesize,
)
from core_basic_capability.speech_tts.voice_cache import (
    VoiceCache,
    get_cache,
    make_key,
)

__all__ = [
    "CACHE_DIR",
    "ENGINE_NAME",
    "MAX_TEXT_CHARS",
    "TTSEngine",
    "VoiceCache",
    "audio_current",
    "audio_is_available",
    "clean_text",
    "get_cache",
    "get_engine",
    "is_available",
    "list_voices",
    "make_key",
    "play",
    "stop",
    "synthesize",
]
