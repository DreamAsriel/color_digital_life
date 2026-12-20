"""完整生命周期钩子：on_start、on_tick、on_msg、on_event、on_stop。"""
from __future__ import annotations

HOOKS = ("on_start", "on_tick", "on_msg", "on_event", "on_stop")

TEMPLATE = '''"""插件示例：{name}"""
PLUGIN = {{
    "name": "{name}",
    "version": "1.0",
    "description": "插件描述",
    "author": "you",
}}

from web_plugin_ecosystem.plugin_system.plugin_api import log


def on_start():
    log.info("插件 {name} 已启动")


def on_tick(state):
    pass


def on_msg(payload):
    pass


def on_event(event):
    pass


def on_stop():
    pass
'''


def scaffold(name: str) -> str:
    return TEMPLATE.format(name=name)
