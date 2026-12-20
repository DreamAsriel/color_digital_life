"""示例插件：情绪回声 —— 在对话后把情绪颜色写进环境日志。"""
PLUGIN = {
    "name": "mood_echo",
    "version": "1.0",
    "description": "把当前情绪颜色写进环境事件，供环境页展示",
    "author": "color",
}

from web_plugin_ecosystem.plugin_system.plugin_api import db, log


def on_start():
    log.info("mood_echo 插件已启动")


def on_msg(payload):
    emotion = payload.get("emotion") or ""
    if not emotion:
        return
    db.col("env_events").insert({"text": f"情绪回声：{emotion}", "at": __import__("time").time(), "kind": "plugin"})
