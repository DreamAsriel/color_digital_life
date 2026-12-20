"""OneBot v11 正向 WebSocket 客户端：主动连接 OneBot 服务端收发 QQ 消息。

工作方式：
- 读取 `platforms.onebot.ws_url`（节点地址）与 `token`（授权 Token），作为客户端主动连接；
  不启动、不注入任何 OneBot 服务端（NapCat / LLOneBot / Lagrange 等由你自己运行）。
- 连接成功后调用 `get_login_info` 核对当前登录的 QQ；若配置了 `self_id` 且不一致则拒绝使用。
- 收到的事件（post_type=message）进入队列，由工作线程交给 onebot_v11.handle_event；
  发送消息/图片/视频通过同一 WebSocket 发送 action，并用 echo 等待响应。
- 断线自动重连（2s → 30s 退避）；按 message_id 去重，避免重连后重复处理。
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import queue
import socket
import ssl
import struct
import threading
import time
import urllib.parse
import uuid

from global_base.config import config
from global_base.observability.logger_core import log

_WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
_DEDUPE_WINDOW = 60.0


class WSError(RuntimeError):
    """WebSocket 连接/协议层错误。"""


class WSTimeout(WSError):
    """读取超时（没有新帧），由调用方决定继续等待。"""


def normalize_ws_url(raw: str) -> str:
    """把用户填的节点地址规范成 ws:// 或 wss:// 地址。

    支持：ws://host:port、wss://host:port/path、http(s):// 自动换成 ws(s)://、
    只填 host:port 自动补 ws://；保留路径与查询参数。
    """
    url = str(raw or "").strip()
    if not url:
        raise ValueError("未填写 OneBot 节点地址")
    low = url.lower()
    if low.startswith("http://"):
        url = "ws://" + url[7:]
    elif low.startswith("https://"):
        url = "wss://" + url[8:]
    elif url.startswith("//"):
        url = "ws:" + url
    elif "://" not in url:
        url = "ws://" + url
    parts = urllib.parse.urlsplit(url)
    if parts.scheme not in ("ws", "wss"):
        raise ValueError("节点地址必须是 ws:// 或 wss:// 开头（例如 ws://127.0.0.1:3001）")
    if not parts.hostname:
        raise ValueError("节点地址缺少主机名（例如 ws://127.0.0.1:3001）")
    return urllib.parse.urlunsplit((parts.scheme, parts.netloc, parts.path or "/", parts.query, ""))


def endpoint() -> str:
    c = config.get("platforms.onebot", {}) or {}
    raw = c.get("ws_url") or c.get("api_url") or ""
    try:
        return normalize_ws_url(raw) if raw else ""
    except Exception:
        return str(raw or "")


class WSClient:
    """最小 RFC6455 客户端（仅标准库）：文本帧、ping/pong、close、分片。"""

    def __init__(self, url: str, token: str = "", timeout: float = 10.0):
        parts = urllib.parse.urlsplit(normalize_ws_url(url))
        self.scheme = parts.scheme
        self.host = parts.hostname or "127.0.0.1"
        self.port = parts.port or (443 if self.scheme == "wss" else 80)
        self.path = parts.path or "/"
        if parts.query:
            self.path += "?" + parts.query
        self.token = str(token or "").strip()
        self.timeout = float(timeout)
        self.sock = None
        self._buf = b""
        self._send_lock = threading.Lock()
        self._send_timeout = max(10.0, self.timeout)

    # ---------- 连接 / 握手 ----------
    def connect(self) -> None:
        try:
            sock = socket.create_connection((self.host, self.port), timeout=self.timeout)
        except socket.gaierror as exc:
            raise WSError(f"无法解析节点地址 {self.host}：{exc}") from exc
        except ConnectionRefusedError as exc:
            raise WSError(f"连接被拒绝：{self.host}:{self.port} 没有可用的 OneBot 服务（请确认服务端已启动、节点地址与端口正确）") from exc
        except socket.timeout as exc:
            raise WSError(f"连接超时：{self.host}:{self.port}") from exc
        except OSError as exc:
            raise WSError(f"无法连接 {self.host}:{self.port}：{exc}") from exc
        if self.scheme == "wss":
            try:
                ctx = ssl.create_default_context()
                sock = ctx.wrap_socket(sock, server_hostname=self.host)
            except Exception as exc:
                try:
                    sock.close()
                except Exception:
                    pass
                raise WSError(f"TLS 握手失败：{exc}") from exc
        sock.settimeout(self.timeout)
        self.sock = sock

        key = base64.b64encode(os.urandom(16)).decode("ascii")
        path = self.path
        if self.token:
            path += ("&" if "?" in path else "?") + "access_token=" + urllib.parse.quote(self.token)
        host_header = self.host
        if ":" in host_header and not host_header.startswith("["):
            host_header = f"[{host_header}]"
        if not ((self.scheme == "ws" and self.port == 80) or (self.scheme == "wss" and self.port == 443)):
            host_header += f":{self.port}"
        lines = [
            f"GET {path} HTTP/1.1",
            f"Host: {host_header}",
            "Upgrade: websocket",
            "Connection: Upgrade",
            f"Sec-WebSocket-Key: {key}",
            "Sec-WebSocket-Version: 13",
            "User-Agent: ColorDigitalLife/1.0",
        ]
        if self.token:
            lines.append(f"Authorization: Bearer {self.token}")
        try:
            sock.sendall(("\r\n".join(lines) + "\r\n\r\n").encode("utf-8"))
            buf = b""
            while b"\r\n\r\n" not in buf:
                chunk = sock.recv(4096)
                if not chunk:
                    raise WSError("WebSocket 握手失败：服务端关闭了连接（请检查节点地址与路径）")
                buf += chunk
                if len(buf) > 65536:
                    raise WSError("WebSocket 握手响应异常")
        except WSError:
            raise
        except socket.timeout as exc:
            raise WSError("WebSocket 握手超时：节点地址可能不是 WebSocket 服务") from exc
        except OSError as exc:
            raise WSError(f"WebSocket 握手失败：{exc}") from exc

        head, rest = buf.split(b"\r\n\r\n", 1)
        header_lines = head.decode("latin-1", "replace").split("\r\n")
        status = header_lines[0] if header_lines else ""
        bits = status.split(" ", 2)
        code = bits[1] if len(bits) > 1 else ""
        if code != "101":
            if code in ("401", "403"):
                raise WSError(f"连接被拒绝（HTTP {code}）：授权 Token 不正确或未授权")
            if code == "404":
                raise WSError("节点地址不存在（HTTP 404）：请检查是否填写了正确的 OneBot 正向 WebSocket 路径")
            raise WSError(f"WebSocket 握手失败：{status[:120]}")
        headers = {}
        for line in header_lines[1:]:
            if ":" in line:
                k, v = line.split(":", 1)
                headers[k.strip().lower()] = v.strip()
        expected = base64.b64encode(hashlib.sha1((key + _WS_GUID).encode("ascii")).digest()).decode("ascii")
        if headers.get("sec-websocket-accept") and headers["sec-websocket-accept"] != expected:
            raise WSError("WebSocket 握手校验失败：目标可能不是标准 WebSocket 服务")
        self._buf = rest

    # ---------- 帧收发 ----------
    def _send_frame(self, opcode: int, payload: bytes = b"") -> None:
        if self.sock is None:
            raise WSError("连接已关闭")
        mask = os.urandom(4)
        n = len(payload)
        header = bytearray([0x80 | opcode])
        if n < 126:
            header.append(0x80 | n)
        elif n < 65536:
            header.append(0x80 | 126)
            header += struct.pack(">H", n)
        else:
            header.append(0x80 | 127)
            header += struct.pack(">Q", n)
        header += mask
        if n:
            payload = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        with self._send_lock:
            try:
                self.sock.settimeout(self._send_timeout)
                self.sock.sendall(bytes(header) + payload)
            except OSError as exc:
                raise WSError(f"发送失败：{exc}") from exc
            finally:
                try:
                    self.sock.settimeout(self.timeout)
                except Exception:
                    pass

    def send_text(self, text: str) -> None:
        self._send_frame(0x1, str(text).encode("utf-8"))

    def _read_frame(self):
        while True:
            if len(self._buf) >= 2:
                b0, b1 = self._buf[0], self._buf[1]
                fin = bool(b0 & 0x80)
                opcode = b0 & 0x0F
                masked = bool(b1 & 0x80)
                n = b1 & 0x7F
                idx = 2
                if n == 126:
                    if len(self._buf) >= 4:
                        n = struct.unpack(">H", self._buf[2:4])[0]
                        idx = 4
                    else:
                        n = None
                elif n == 127:
                    if len(self._buf) >= 10:
                        n = struct.unpack(">Q", self._buf[2:10])[0]
                        idx = 10
                    else:
                        n = None
                if n is not None:
                    need = idx + (4 if masked else 0) + n
                    if len(self._buf) >= need:
                        if masked:
                            key = self._buf[idx:idx + 4]
                            start = idx + 4
                            payload = bytes(b ^ key[i % 4] for i, b in enumerate(self._buf[start:start + n]))
                        else:
                            payload = self._buf[idx:idx + n]
                        self._buf = self._buf[need:]
                        return fin, opcode, payload
            if self.sock is None:
                raise WSError("连接已关闭")
            try:
                chunk = self.sock.recv(65536)
            except socket.timeout:
                raise WSTimeout()
            except OSError as exc:
                raise WSError(f"连接已断开：{exc}") from exc
            if not chunk:
                raise WSError("连接已被服务端关闭")
            self._buf += chunk

    def recv(self):
        """返回 ("text", bytes) / ("binary", bytes) / ("close", bytes)；自动处理 ping/pong 与分片。"""
        parts = []
        kind = None
        while True:
            fin, opcode, payload = self._read_frame()
            if opcode == 0x9:  # ping
                try:
                    self._send_frame(0xA, payload)
                except Exception:
                    pass
                continue
            if opcode == 0xA:  # pong
                continue
            if opcode == 0x8:  # close
                return "close", payload
            if opcode in (0x1, 0x2):
                kind = "text" if opcode == 0x1 else "binary"
                parts = [payload]
            elif opcode == 0x0:
                parts.append(payload)
            else:
                continue
            if fin:
                return kind, b"".join(parts)

    def close(self) -> None:
        sock, self.sock = self.sock, None
        if sock is None:
            return
        try:
            self._send_frame(0x8, struct.pack(">H", 1000))
        except Exception:
            pass
        try:
            sock.close()
        except Exception:
            pass


def _login_over_ws(ws: WSClient, expected_self_id: str = "") -> dict:
    """握手后调用 get_login_info 验证对端是 OneBot v11，并取回登录 QQ。"""
    echo = "cdl-login-" + uuid.uuid4().hex[:10]
    ws.send_text(json.dumps({"action": "get_login_info", "params": {}, "echo": echo}, ensure_ascii=False))
    deadline = time.time() + 8.0
    while time.time() < deadline:
        try:
            kind, data = ws.recv()
        except WSTimeout:
            continue
        if kind == "close":
            raise WSError("连接被服务端关闭（可能是授权 Token 不正确，或服务端拒绝了连接）")
        if kind != "text":
            continue
        try:
            msg = json.loads(data.decode("utf-8", "replace"))
        except Exception:
            continue
        if not isinstance(msg, dict) or msg.get("echo") != echo:
            continue
        if msg.get("status") == "ok" or msg.get("retcode") == 0:
            info = msg.get("data") or {}
            return info if isinstance(info, dict) else {}
        raise WSError("OneBot 返回错误：" + str(msg.get("wording") or msg.get("message") or msg.get("retcode")))
    raise WSError("已连接 WebSocket，但 OneBot 没有响应 get_login_info：请确认节点地址是 OneBot v11 正向 WebSocket 地址")


def test_connection(ws_url: str, token: str = "", expected_self_id: str = "") -> dict:
    """临时连接测试：不依赖已保存配置，用于「测试连接」与保存前校验。"""
    started = time.time()
    ws = None
    try:
        url = normalize_ws_url(ws_url)
        ws = WSClient(url, token or "")
        ws.connect()
        info = _login_over_ws(ws, expected_self_id)
        actual = str(info.get("user_id") or "")
        nickname = str(info.get("nickname") or "")
        expected = str(expected_self_id or "").strip()
        if expected and actual and actual != expected:
            return {"ok": False, "latency": round(time.time() - started, 3),
                    "msg": f"已连上，但登录 QQ 不一致：期望 {expected}，实际 {actual}" + (f"（{nickname}）" if nickname else ""),
                    "self_id": actual, "nickname": nickname}
        return {"ok": True, "latency": round(time.time() - started, 3),
                "msg": f"连接正常，已登录 QQ {actual or '未知'}" + (f"（{nickname}）" if nickname else ""),
                "self_id": actual, "nickname": nickname}
    except Exception as exc:
        return {"ok": False, "latency": round(time.time() - started, 3), "msg": str(exc)[:220]}
    finally:
        if ws is not None:
            try:
                ws.close()
            except Exception:
                pass


class OneBotClient:
    def __init__(self):
        self._lock = threading.RLock()
        self._ws_lock = threading.Lock()
        self._pending_lock = threading.Lock()
        self._pending: dict[str, dict] = {}
        self._events: "queue.Queue[dict | None]" = queue.Queue()
        self._dedupe: dict[str, float] = {}
        self._stop_ev = threading.Event()
        self._thread: threading.Thread | None = None
        self._worker: threading.Thread | None = None
        self._ws: WSClient | None = None
        self._state = "stopped"
        self._status = {
            "state": "stopped", "detail": "未连接", "connected": False,
            "self_id": "", "nickname": "", "last_error": "",
            "connected_at": 0.0, "last_event_at": 0.0, "events": 0, "reconnects": 0,
            "ws_url": "", "started_at": 0.0,
        }
        self._has_connected = False

    # ---------- 状态 ----------
    def status(self) -> dict:
        c = config.get("platforms.onebot", {}) or {}
        with self._lock:
            data = dict(self._status)
        data.update({
            "enabled": bool(c.get("enabled")),
            "ws_url": endpoint(),
            "token_set": bool(str(c.get("token") or "").strip()),
            "expected_self_id": str(c.get("self_id") or "").strip(),
            "connected": bool(data.get("state") == "connected" and data.get("connected")),
        })
        return data

    def _set_state(self, state: str, detail: str = "", last_error: str | None = None) -> None:
        with self._lock:
            self._state = state
            self._status["state"] = state
            self._status["detail"] = detail
            self._status["connected"] = state == "connected"
            if last_error is not None:
                self._status["last_error"] = last_error

    # ---------- 生命周期 ----------
    def start(self) -> None:
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return
            stop = threading.Event()
            self._stop_ev = stop
            # 清理上一轮遗留的事件/停止哨兵，避免新工作线程一启动就退出
            while True:
                try:
                    self._events.get_nowait()
                except queue.Empty:
                    break
            self._status["started_at"] = time.time()
            self._thread = threading.Thread(target=self._run, args=(stop,), name="onebot-ws", daemon=True)
            self._worker = threading.Thread(target=self._work, args=(stop,), name="onebot-events", daemon=True)
            self._thread.start()
            self._worker.start()
        log.info("OneBot 客户端启动（连接 OneBot 服务端）")

    def stop(self) -> None:
        with self._lock:
            stop = self._stop_ev
            stop.set()
            ws = self._ws
            thread, worker = self._thread, self._worker
            self._thread = None
            self._worker = None
        with self._ws_lock:
            if ws is not None:
                try:
                    ws.close()
                except Exception:
                    pass
        self._fail_pending("OneBot 客户端已停止")
        if worker is not None:
            self._events.put(None)
        if thread is not None and thread.is_alive():
            thread.join(timeout=3.0)
        if worker is not None and worker.is_alive():
            worker.join(timeout=5.0)
        self._set_state("stopped", "已断开", last_error="")

    def restart(self) -> None:
        self.stop()
        time.sleep(0.15)
        self.start()

    def start_if_enabled(self) -> None:
        c = config.get("platforms.onebot", {}) or {}
        if c.get("enabled"):
            self.start()

    # ---------- 发送动作 ----------
    def call_action(self, action: str, params: dict | None = None, timeout: float = 10.0) -> dict:
        deadline = time.time() + 3.0
        ws = None
        while True:
            with self._ws_lock:
                ws = self._ws
            st = self._state
            if ws is not None and st == "connected":
                break
            if st in ("connecting", "authenticating") and time.time() < deadline:
                time.sleep(0.1)
                continue
            raise RuntimeError("OneBot 未连接：" + (self._status.get("last_error") or "请先在接入页填写节点地址与 Token 并保存"))
        echo = "cdl-" + str(int(time.time() * 1000)) + "-" + uuid.uuid4().hex[:6]
        entry = {"ev": threading.Event(), "response": None, "error": None}
        with self._pending_lock:
            self._pending[echo] = entry
        try:
            ws.send_text(json.dumps({"action": action, "params": params or {}, "echo": echo}, ensure_ascii=False))
        except Exception as exc:
            with self._pending_lock:
                self._pending.pop(echo, None)
            raise RuntimeError(f"OneBot 发送失败：{exc}") from exc
        if not entry["ev"].wait(timeout):
            with self._pending_lock:
                self._pending.pop(echo, None)
            raise RuntimeError(f"OneBot 动作超时（{action}）")
        if entry["error"]:
            raise RuntimeError(entry["error"])
        return entry["response"] or {}

    def _resolve(self, echo: str, msg: dict) -> None:
        with self._pending_lock:
            entry = self._pending.pop(echo, None)
        if entry is not None:
            entry["response"] = msg
            entry["ev"].set()

    def _fail_pending(self, reason: str) -> None:
        with self._pending_lock:
            items = list(self._pending.items())
            self._pending.clear()
        for _, entry in items:
            entry["error"] = reason
            entry["ev"].set()

    # ---------- 连接线程 ----------
    def _run(self, stop: threading.Event) -> None:
        backoff = 2.0
        while not stop.is_set():
            c = config.get("platforms.onebot", {}) or {}
            raw = str(c.get("ws_url") or c.get("api_url") or "").strip()
            if not raw:
                self._set_state("unconfigured", "还没有填写 OneBot 节点地址")
                stop.wait(2.0)
                continue
            try:
                url = normalize_ws_url(raw)
            except Exception as exc:
                msg = str(exc)[:200]
                self._set_state("disconnected", msg, last_error=msg)
                stop.wait(5.0)
                continue
            self._set_state("connecting", f"正在连接 {url}")
            ws = WSClient(url, str(c.get("token") or ""))
            try:
                ws.connect()
            except Exception as exc:
                msg = str(exc)[:220]
                self._set_state("disconnected", msg, last_error=msg)
                log.warning("OneBot 连接失败", {"ws_url": url, "err": msg})
                stop.wait(backoff)
                backoff = min(30.0, backoff * 2)
                continue
            with self._ws_lock:
                self._ws = ws
            try:
                info = _login_over_ws(ws, str(c.get("self_id") or ""))
                actual = str(info.get("user_id") or "")
                expected = str(c.get("self_id") or "").strip()
                if expected and actual and expected != actual:
                    raise WSError(f"登录 QQ 与配置不一致：期望 {expected}，实际登录 {actual}（{info.get('nickname', '')}）")
                with self._lock:
                    if self._status.get("connected_at"):
                        self._status["reconnects"] = int(self._status.get("reconnects") or 0) + 1
                    self._status["self_id"] = actual
                    self._status["nickname"] = str(info.get("nickname") or "")
                    self._status["connected_at"] = time.time()
                    self._status["last_error"] = ""
                    self._status["ws_url"] = url
                    self._has_connected = True
                self._set_state("connected", f"已连接 QQ {actual or '未知'}")
                backoff = 2.0
                log.info("OneBot 已连接", {"ws_url": url, "self_id": actual})
                self._recv_loop(ws, stop, actual)
            except Exception as exc:
                msg = str(exc)[:220]
                self._set_state("disconnected", msg, last_error=msg)
                log.warning("OneBot 连接中断", {"ws_url": url, "err": msg})
            finally:
                with self._ws_lock:
                    if self._ws is ws:
                        self._ws = None
                try:
                    ws.close()
                except Exception:
                    pass
                self._fail_pending("OneBot 连接断开")
            if stop.is_set():
                break
            stop.wait(backoff)
            backoff = min(30.0, backoff * 2)

    def _recv_loop(self, ws: WSClient, stop: threading.Event, self_id: str) -> None:
        while not stop.is_set():
            try:
                kind, data = ws.recv()
            except WSTimeout:
                continue
            except WSError as exc:
                msg = str(exc)[:220]
                self._set_state("disconnected", msg, last_error=msg)
                return
            if kind == "close":
                self._set_state("disconnected", "服务端关闭了连接", last_error="服务端关闭了连接")
                return
            if kind != "text":
                continue
            try:
                msg = json.loads(data.decode("utf-8", "replace"))
            except Exception:
                continue
            if not isinstance(msg, dict):
                continue
            echo = msg.get("echo")
            if echo:
                self._resolve(str(echo), msg)
                continue
            if msg.get("post_type"):
                self._on_event(msg, self_id)

    def _on_event(self, event: dict, self_id: str) -> None:
        if event.get("post_type") != "message":
            return
        uid = str(event.get("user_id") or "")
        if uid and self_id and uid == self_id:
            return
        key = self._dedupe_key(event)
        if key:
            now = time.time()
            expires = self._dedupe.get(key)
            if expires and expires > now:
                return
            self._dedupe[key] = now + _DEDUPE_WINDOW
            if len(self._dedupe) > 1000:
                for k, exp in list(self._dedupe.items()):
                    if exp <= now:
                        self._dedupe.pop(k, None)
        self._events.put(event)

    @staticmethod
    def _dedupe_key(event: dict) -> str:
        mid = str(event.get("message_id") or "")
        if not mid or mid == "0":
            return ""
        if event.get("message_type") == "group":
            chat = "group:" + str(event.get("group_id") or "")
        else:
            chat = "private:" + str(event.get("user_id") or "")
        return chat + "|" + mid

    # ---------- 事件工作线程 ----------
    def _work(self, stop: threading.Event) -> None:
        while not stop.is_set():
            try:
                event = self._events.get(timeout=0.5)
            except queue.Empty:
                continue
            if event is None or stop.is_set():
                break
            try:
                from cross_platform_identity.third_platform import onebot_v11
                from global_base.database.base_db import db
                result = onebot_v11.handle_event(event)
                db.col("platform_events").insert({
                    "platform": "onebot", "at": time.time(), "source": "ws",
                    "event": {k: event.get(k) for k in ("post_type", "message_type", "user_id", "group_id", "message_id")},
                    "handled": bool(result.get("ok")),
                })
            except Exception as exc:
                log.error("OneBot 事件处理失败", {"err": repr(exc)[:200]})
            with self._lock:
                self._status["events"] = int(self._status.get("events") or 0) + 1
                self._status["last_event_at"] = time.time()


client = OneBotClient()


def call_action(action: str, params: dict | None = None, timeout: float = 10.0) -> dict:
    return client.call_action(action, params, timeout)


def status() -> dict:
    return client.status()


def start() -> None:
    client.start()


def stop() -> None:
    client.stop()


def restart() -> None:
    client.restart()


def start_if_enabled() -> None:
    client.start_if_enabled()
