"""虚拟环境可视化：把生命状态映射成渲染参数（供前端 canvas 使用）。"""
from __future__ import annotations

EMOTION_TINT = {
    "开心": (255, 180, 92), "兴奋": (255, 138, 92), "温柔": (255, 158, 199),
    "平静": (127, 168, 255), "疲惫": (90, 100, 120), "困倦": (77, 86, 107),
    "低落": (74, 90, 128), "烦躁": (196, 100, 79), "委屈": (138, 111, 176),
    "害羞": (217, 138, 168),
}
SCENE_COLORS = {
    "home": (42, 36, 56), "school": (29, 36, 51), "mall": (26, 31, 43),
    "cafe": (36, 29, 26), "park": (19, 31, 26), "night_street": (12, 16, 28),
}


def render_params(state: dict) -> dict:
    energy = float(state.get("energy", 80))
    emotion = state.get("emotion", "平静")
    tint = EMOTION_TINT.get(emotion, (127, 168, 255))
    base = SCENE_COLORS.get(state.get("scene", "home"), (42, 36, 56))
    light = 0.25 + energy / 100.0 * 0.75
    return {
        "tint": "#%02x%02x%02x" % tint,
        "base": "#%02x%02x%02x" % base,
        "light": round(light, 3),
        "particles": float(state.get("particles", 0.4)),
        "weather": state.get("weather", "clear"),
        "sleeping": bool(state.get("sleeping")),
    }


def fog_alpha(energy: float, weather: str) -> float:
    a = 0.05 + (1 - energy / 100.0) * 0.12
    if weather in ("fog", "rain"):
        a += 0.08
    return round(min(0.35, a), 3)
