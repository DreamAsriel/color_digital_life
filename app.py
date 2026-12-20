"""color_digital_life 启动入口。

用法：
    runtime\\python\\python.exe app.py [--port 8765] [--no-browser]
"""
from __future__ import annotations

import json
import os
import socket
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

ROOT = os.path.dirname(os.path.abspath(__file__))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from global_base.config import config                     # noqa: E402
from global_base.database.base_db import db               # noqa: E402
from global_base.observability.logger_core import log      # noqa: E402
from global_base.utils import file_io                      # noqa: E402
from global_base.utils.life_cycle_tick import lifecycle     # noqa: E402

BANNER = r"""
   ____      _              ____  _       _        _     _  __
  / ___|___ | | ___  _ __  |  _ \(_) __ _| |_ __ _| |   (_)/ _| ___
 | |   / _ \| |/ _ \| '__| | | | | |/ _` | __/ _` | |   | | |_ / _ \
 | |__| (_) | | (_) | |    | |_| | | (_| | || (_| | |___| |  _|  __/
  \____\___/|_|\___/|_|    |____/|_|\__, |\__\__,_|_____|_|_|  \___|
                                    |___/
"""


def _ensure_structure() -> None:
    for rel in ("data/personality", "data/memory", "data/learning", "data/state_snapshot",
                "data/env_event", "data/cache/tts", "data/cache/images", "data/logs",
                "data/db", "data/backups"):
        file_io.ensure_dir(os.path.join(ROOT, rel))


def _free_port(start: int, host: str = "127.0.0.1", tries: int = 20) -> int:
    for port in range(start, start + tries):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                s.bind((host, port))
                return port
            except OSError:
                continue
    raise RuntimeError("没有可用端口")


def _seed() -> None:
    from core_basic_capability import language_postproc
    language_postproc.list_personas()  # 首次运行会写入 personality.md
    if not db.get_kv("activity_map"):
        from life_state_flow.bio_clock_sleep import schedule
        schedule.set_activity_map({str(h): v for h, v in schedule.DEFAULT_MAP.items()})
    if not db.col("memories").all():
        from core_basic_capability.memory_system import embedding_rerank
        embedding_rerank.add("第一次醒来，屏幕的光有点刺眼，但很快习惯了。", kind="event", importance=0.7)
        embedding_rerank.add("对方说喜欢安静的音乐，我记下了。", kind="preference", importance=0.65, valence=0.3)
        embedding_rerank.add("有点怕黑，但不太想说出口。", kind="emotion", importance=0.55, valence=-0.25)
    if not db.col("knowledge").all():
        from core_basic_capability import learning_knows
        learning_knows.add("在吗 = 有话想说", "对方发「在吗」的时候，通常是有事但不好意思直接开口，先接住情绪再问。", "关系", ["黑话"])
        learning_knows.add("雨天偏好", "她喜欢下雨的声音，但打雷会让她有点紧张，这种时候不要说「别怕」。", "偏好", ["天气"])
    if not db.col("relations").all():
        db.col("relations").insert({
            "platform": "qq", "session": "private", "user": "主人", "level": 0.7,
            "tone": "亲近但不过分黏人", "note": "主要对话对象，工作日的晚上在线居多",
        }, prefix="rel_")


class Handler(BaseHTTPRequestHandler):
    server_version = "ColorLife/3.0"
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        if "api" in (args[0] if args else ""):
            return

    def _read_body(self) -> bytes:
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        return self.rfile.read(length) if length else b""

    def _send(self, status: int, payload: object, content_type: str = "application/json; charset=utf-8") -> None:
        if content_type.startswith("application/json") and not isinstance(payload, (bytes, bytearray)):
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        else:
            body = payload if isinstance(payload, (bytes, bytearray)) else str(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _handle(self, method: str) -> None:
        from web_plugin_ecosystem.web_backend import global_dispatch, ui_core
        try:
            body = self._read_body()
            path = self.path
            if path.startswith("/api"):
                headers = {k.lower(): v for k, v in self.headers.items()}
                status, payload, kind = global_dispatch.handle(method, path, body, headers)
                if kind == "json":
                    self._send(status, payload, "application/json; charset=utf-8")
                elif kind == "audio/wav":
                    self._send(status, payload, "audio/wav")
                elif kind == "image/svg+xml":
                    self._send(status, payload, "image/svg+xml")
                else:
                    self._send(status, payload, kind)
                return
            data, ctype, status = ui_core.resolve(path.split("?")[0])
            self._send(status, data, ctype)
        except Exception as exc:
            log.exception("请求处理异常", {"path": self.path, "err": repr(exc)[:200]})
            try:
                self._send(500, {"ok": False, "error": "internal error"})
            except Exception:
                pass

    def do_GET(self):
        self._handle("GET")

    def do_POST(self):
        self._handle("POST")

    def do_HEAD(self):
        self._handle("GET")


def main() -> int:
    args = sys.argv[1:]
    port_arg = None
    no_browser = "--no-browser" in args
    for i, a in enumerate(args):
        if a == "--port" and i + 1 < len(args):
            port_arg = int(args[i + 1])
        elif a.startswith("--port="):
            port_arg = int(a.split("=", 1)[1])

    print(BANNER)
    _ensure_structure()
    _seed()

    from global_base.auth import auth_core
    init_auth = auth_core.ensure_initial_password()

    from web_plugin_ecosystem.plugin_system.plugin_manager import manager
    from web_plugin_ecosystem.plugin_system.plugin_hot_reload import hot_reloader
    manager.discover()
    hot_reloader.start()

    lifecycle.start()

    try:
        from cross_platform_identity.third_platform import onebot_client
        onebot_client.start_if_enabled()
    except Exception as exc:
        log.warning("OneBot 客户端启动失败", {"err": repr(exc)[:160]})

    host = config.get("web.host", "127.0.0.1")
    start_port = port_arg or int(config.get("web.port", 8765))
    port = _free_port(start_port, host)
    httpd = ThreadingHTTPServer((host, port), Handler)
    httpd.daemon_threads = True
    url = f"http://{host}:{port}/"
    file_io.write_json(os.path.join(ROOT, "data", "runtime.json"), {"url": url, "port": port, "pid": os.getpid(),
                                                                  "started_at": time.time()})
    log.info("服务启动", {"url": url, "port": port})
    print("=" * 66)
    print(f"  Color 数字生命 已启动 ->  {url}")
    if init_auth.get("password"):
        print(f"  初始随机密码：{init_auth['password']}（登录后必须修改）")
        print(f"  密码已保存到：{init_auth['path']}")
    elif init_auth.get("must_change"):
        print(f"  首次登录须修改密码；初始密码见：{init_auth['path']}")
    else:
        print("  登录密码：使用你已设置的密码")
    print("  关闭本窗口即退出；日志见 data/logs/system.log")
    print("=" * 66)

    if config.get("web.open_browser", True) and not no_browser:
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()

    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n正在退出……")
    finally:
        try:
            from cross_platform_identity.third_platform import onebot_client
            onebot_client.stop()
        except Exception:
            pass
        lifecycle.stop()
        try:
            from life_state_flow.energy_emotion_flow import life_state
            life_state.save()
        except Exception:
            pass
        httpd.server_close()
        log.info("服务已停止")
    return 0


if __name__ == "__main__":
    sys.exit(main())
