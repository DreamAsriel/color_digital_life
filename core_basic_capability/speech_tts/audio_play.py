"""WAV 音频播放：优先 ``winsound`` 异步播放，失败时回退 Windows MCI。

``play(path)`` 立即返回，不阻塞调用方；重复播放会先停止上一段音频。
``stop()`` 停止并释放 MCI 句柄；``is_available()`` 判断当前环境是否能播放。
"""
from __future__ import annotations

import ctypes
import os
import threading
from pathlib import Path

try:  # Windows 标准库；非 Windows 环境导入失败时走 MCI 判断
    import winsound
except Exception:  # pragma: no cover - 仅在非 Windows 触发
    winsound = None  # type: ignore[assignment]

_MCI_ALIAS = "color_digital_life_tts"
_MCI_BUFFER = 512

_lock = threading.RLock()
_current: str = ""
_mci_open = False
_winmm = None

if os.name == "nt":
    try:
        _winmm = ctypes.WinDLL("winmm")  # type: ignore[attr-defined]
        _winmm.mciSendStringW.argtypes = [
            ctypes.c_wchar_p,
            ctypes.c_wchar_p,
            ctypes.c_uint,
            ctypes.c_void_p,
        ]
        _winmm.mciSendStringW.restype = ctypes.c_uint
    except Exception:
        _winmm = None


# --------------------------------------------------------------------------
# MCI 内部实现（调用方需持有 _lock）
# --------------------------------------------------------------------------
def _mci_command_locked(command: str) -> int:
    if _winmm is None:
        return 1
    buffer = ctypes.create_unicode_buffer(_MCI_BUFFER)
    try:
        return int(_winmm.mciSendStringW(command, buffer, _MCI_BUFFER, None))
    except Exception:
        return 1


def _mci_close_locked() -> None:
    global _mci_open
    if _mci_open and _winmm is not None:
        try:
            _mci_command_locked(f"close {_MCI_ALIAS}")
        except Exception:
            pass
    _mci_open = False


def _mci_play_locked(path: str) -> bool:
    global _mci_open
    if _winmm is None:
        return False
    _mci_close_locked()
    # 先按 waveaudio 打开；失败时退回自动识别格式
    if _mci_command_locked(f'open "{path}" type waveaudio alias {_MCI_ALIAS}') != 0:
        if _mci_command_locked(f'open "{path}" alias {_MCI_ALIAS}') != 0:
            return False
    _mci_open = True
    if _mci_command_locked(f"play {_MCI_ALIAS}") != 0:
        _mci_close_locked()
        return False
    return True


# --------------------------------------------------------------------------
# 公开接口
# --------------------------------------------------------------------------
def is_available() -> bool:
    """当前进程是否有可用的播放后端。"""
    return winsound is not None or _winmm is not None


def play(path: str | Path) -> bool:
    """异步播放 WAV 文件，返回是否成功启动播放。"""
    global _current
    try:
        target = Path(str(path)).expanduser()
        if not target.is_file():
            return False
        absolute = str(target.resolve())
    except (OSError, ValueError):
        return False

    with _lock:
        stop()
        if winsound is not None:
            try:
                winsound.PlaySound(
                    absolute,
                    winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT,
                )
                _current = absolute
                return True
            except Exception:
                pass
        if _mci_play_locked(absolute):
            _current = absolute
            return True
        return False


def stop() -> None:
    """停止当前播放并释放 MCI 句柄（可重复调用）。"""
    global _current
    with _lock:
        _current = ""
        if winsound is not None:
            try:
                winsound.PlaySound(None, winsound.SND_PURGE)
            except Exception:
                try:
                    winsound.PlaySound(None, 0)
                except Exception:
                    pass
        _mci_close_locked()


def current() -> str:
    """返回当前正在播放（或最近播放）的文件路径，空闲时为空字符串。"""
    with _lock:
        return _current


__all__ = ["current", "is_available", "play", "stop"]
