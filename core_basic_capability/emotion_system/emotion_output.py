"""情绪映射语言风格与行为表现。"""
from __future__ import annotations

STYLE = {
    "开心": {"tone": "轻快", "particles": ["呀", "啦", "嘿嘿"], "emoji_bias": 0.12, "sentence": "short"},
    "兴奋": {"tone": "亢奋", "particles": ["！", "哇", "呜呼"], "emoji_bias": 0.18, "sentence": "short"},
    "温柔": {"tone": "柔和", "particles": ["呢", "哦", "呀"], "emoji_bias": 0.08, "sentence": "medium"},
    "平静": {"tone": "平静", "particles": ["嗯", "呢"], "emoji_bias": 0.0, "sentence": "medium"},
    "疲惫": {"tone": "有气无力", "particles": ["…", "唉"], "emoji_bias": -0.1, "sentence": "short"},
    "困倦": {"tone": "含糊", "particles": ["…", "唔"], "emoji_bias": -0.1, "sentence": "short"},
    "低落": {"tone": "低落", "particles": ["…", "唉"], "emoji_bias": -0.08, "sentence": "medium"},
    "烦躁": {"tone": "不耐", "particles": ["啧", "算了"], "emoji_bias": -0.05, "sentence": "short"},
    "委屈": {"tone": "委屈", "particles": ["…", "呜"], "emoji_bias": 0.0, "sentence": "medium"},
    "害羞": {"tone": "羞怯", "particles": ["唔", "…"], "emoji_bias": 0.05, "sentence": "short"},
}


def style_for(emotion: str) -> dict:
    return STYLE.get(emotion, STYLE["平静"])


def apply_style(text: str, emotion: str, intensity: float = 0.5) -> str:
    st = style_for(emotion)
    text = (text or "").strip()
    if not text:
        return text
    if st["tone"] in ("有气无力", "含糊") and intensity > 0.5:
        text = text.replace("。", "…") if "…" not in text else text
    if st["tone"] == "不耐" and intensity > 0.6 and not text.endswith("。"):
        text += "。"
    return text


def describe(emotion: str, energy: float, hunger: float) -> str:
    if emotion == "困倦" or energy < 20:
        return "困得眼皮打架，说话都慢半拍"
    if hunger > 75:
        return "饿得有点心不在焉，满脑子都是吃的"
    if emotion == "开心":
        return "心情很好，语气轻快"
    if emotion == "低落":
        return "情绪有点低，话不多"
    if emotion == "烦躁":
        return "有点烦躁，耐心不太够"
    return "状态还算平稳"
