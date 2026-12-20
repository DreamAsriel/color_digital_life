"""基于 Windows SAPI（System.Speech）的中文语音合成引擎。

只用标准库：通过 PowerShell 调用 ``System.Speech.Synthesis.SpeechSynthesizer``
把文本合成为 WAV。中文文本由 Python 以 UTF-8 写入临时 .txt，再由 PowerShell
用 ``[IO.File]::ReadAllText(..., UTF8)`` 读取，避免命令行编码丢字；
PowerShell 脚本通过 ``-EncodedCommand``（UTF-16LE + base64）传入。

对外约定：
- ``TTSEngine.synthesize(text, voice="", rate=1.0, volume=0.9) -> dict``
- ``list_voices() -> list[dict]``
- 失败只返回 ``{"ok": False, "error": "..."}``，不向调用方抛异常。
"""
from __future__ import annotations

import base64
import json
import math
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
import uuid
import wave
from pathlib import Path

from global_base.config import config
from global_base.observability.logger_core import log
from global_base.utils import file_io

from core_basic_capability.speech_tts.voice_cache import VoiceCache, get_cache, make_key

ROOT = file_io.ROOT
CACHE_DIR = ROOT / "data" / "cache" / "tts"

ENGINE_NAME = "sapi"
MAX_TEXT_CHARS = 600
DEFAULT_TIMEOUT = 120.0
VOICE_CACHE_TTL = 300.0

# --------------------------------------------------------------------------
# PowerShell 脚本：通过环境变量传参，文本从 UTF-8 临时文件读取
# --------------------------------------------------------------------------
PS_SCRIPT_SYNTH = r"""
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
try {
    if ([Environment]::OSVersion.Platform -ne [PlatformID]::Win32NT) { throw 'Windows only' }
} catch { }
$synth = $null
try {
    Add-Type -AssemblyName System.Speech
} catch {
    [Console]::Error.Write('TTS_ERROR: System.Speech unavailable: ' + $_.Exception.Message)
    exit 2
}
try {
    [Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false)
} catch { }
try {
    $text = [IO.File]::ReadAllText($env:COLOR_TTS_TEXT, [Text.Encoding]::UTF8)
    if ([string]::IsNullOrWhiteSpace($text)) { throw 'empty text' }
    $synth = New-Object System.Speech.Synthesis.SpeechSynthesizer
    if ($env:COLOR_TTS_VOICE) {
        try { $synth.SelectVoice($env:COLOR_TTS_VOICE) } catch { }
    }
    $rate = 0
    [void][int]::TryParse($env:COLOR_TTS_RATE, [ref]$rate)
    if ($rate -lt -10) { $rate = -10 }
    if ($rate -gt 10) { $rate = 10 }
    $volume = 90
    [void][int]::TryParse($env:COLOR_TTS_VOLUME, [ref]$volume)
    if ($volume -lt 0) { $volume = 0 }
    if ($volume -gt 100) { $volume = 100 }
    $synth.Rate = $rate
    $synth.Volume = $volume
    $format = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(22050, [System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen, [System.Speech.AudioFormat.AudioChannel]::Mono)
    $synth.SetOutputToWaveFile($env:COLOR_TTS_OUT, $format)
    $synth.Speak($text)
    $synth.SetOutputToNull()
    $outFile = Get-Item -LiteralPath $env:COLOR_TTS_OUT
    if ($outFile.Length -le 0) { throw 'wav file is empty' }
    [Console]::Out.Write('OK')
    exit 0
} catch {
    [Console]::Error.Write('TTS_ERROR: ' + $_.Exception.GetType().Name + ': ' + $_.Exception.Message)
    exit 1
} finally {
    if ($null -ne $synth) { try { $synth.Dispose() } catch { } }
}
"""

# --------------------------------------------------------------------------
# PowerShell 脚本（降级）：走 SAPI COM（SAPI.SpVoice + SAPI.SpFileStream）
# 当 System.Speech 拿不到语音令牌（例如受限令牌/非交互会话）时再试一次。
# --------------------------------------------------------------------------
PS_SCRIPT_COM = r"""
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$stream = $null
$voice = $null
try {
    [Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false)
} catch { }
try {
    $text = [IO.File]::ReadAllText($env:COLOR_TTS_TEXT, [Text.Encoding]::UTF8)
    if ([string]::IsNullOrWhiteSpace($text)) { throw 'empty text' }
    $stream = New-Object -ComObject SAPI.SpFileStream
    # SAFT22kHz16BitMono = 22
    try { $stream.Format.Type = 22 } catch { }
    # SSFMCreateForWrite = 3
    $stream.Open($env:COLOR_TTS_OUT, 3, $false)
    $voice = New-Object -ComObject SAPI.SpVoice
    if ($env:COLOR_TTS_VOICE) {
        try {
            foreach ($token in $voice.GetVoices()) {
                if ([string]$token.GetDescription() -eq $env:COLOR_TTS_VOICE) {
                    $voice.Voice = $token
                    break
                }
            }
        } catch { }
    }
    $rate = 0
    [void][int]::TryParse($env:COLOR_TTS_RATE, [ref]$rate)
    if ($rate -lt -10) { $rate = -10 }
    if ($rate -gt 10) { $rate = 10 }
    $volume = 90
    [void][int]::TryParse($env:COLOR_TTS_VOLUME, [ref]$volume)
    if ($volume -lt 0) { $volume = 0 }
    if ($volume -gt 100) { $volume = 100 }
    try { $voice.Rate = $rate } catch { }
    try { $voice.Volume = $volume } catch { }
    $voice.AudioOutputStream = $stream
    # SVSFDefault = 0（同步等待合成完成）
    [void]$voice.Speak($text, 0)
    $stream.Close()
    $outFile = Get-Item -LiteralPath $env:COLOR_TTS_OUT
    if ($outFile.Length -le 0) { throw 'wav file is empty' }
    [Console]::Out.Write('OK')
    exit 0
} catch {
    [Console]::Error.Write('TTS_ERROR: ' + $_.Exception.GetType().Name + ': ' + $_.Exception.Message)
    exit 1
} finally {
    if ($null -ne $stream) {
        try { $stream.Close() } catch { }
        try { [void][Runtime.InteropServices.Marshal]::ReleaseComObject($stream) } catch { }
    }
    if ($null -ne $voice) {
        try { [void][Runtime.InteropServices.Marshal]::ReleaseComObject($voice) } catch { }
    }
}
"""

PS_SCRIPT_VOICES = r"""
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$synth = $null
try {
    Add-Type -AssemblyName System.Speech
    [Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false)
} catch {
    [Console]::Error.Write('TTS_ERROR: System.Speech unavailable: ' + $_.Exception.Message)
    exit 2
}
try {
    $synth = New-Object System.Speech.Synthesis.SpeechSynthesizer
    $items = @()
    foreach ($installed in $synth.GetInstalledVoices()) {
        $info = $installed.VoiceInfo
        $items += [pscustomobject]@{
            name = [string]$info.Name
            culture = [string]$info.Culture.Name
            gender = [string]$info.Gender
        }
    }
    if ($items.Count -eq 0) {
        [Console]::Out.Write('[]')
    } else {
        [Console]::Out.Write((ConvertTo-Json -InputObject @($items) -Compress -Depth 3))
    }
    exit 0
} catch {
    [Console]::Error.Write('TTS_ERROR: ' + $_.Exception.GetType().Name + ': ' + $_.Exception.Message)
    exit 1
} finally {
    if ($null -ne $synth) { try { $synth.Dispose() } catch { } }
}
"""

# --------------------------------------------------------------------------
# 基础工具
# --------------------------------------------------------------------------
# 合成尝试顺序：System.Speech 优先，失败后换 STA / SAPI COM 再试
_SYNTH_ATTEMPTS: tuple[tuple[str, str, bool], ...] = (
    ("System.Speech", PS_SCRIPT_SYNTH, False),
    ("System.Speech -Sta", PS_SCRIPT_SYNTH, True),
    ("SAPI COM", PS_SCRIPT_COM, False),
    ("SAPI COM -Sta", PS_SCRIPT_COM, True),
)

_FAILURE_LOCK = threading.RLock()
_FAILURE_UNTIL = 0.0
_FAILURE_ERROR = ""
_FAILURE_TTL = 60.0

_MARKDOWN_SUBS: tuple[tuple[re.Pattern, str], ...] = (
    (re.compile(r"```.*?```", re.S), " "),
    (re.compile(r"~~~.*?~~~", re.S), " "),
    (re.compile(r"`+([^`\n]+)`+"), r"\1"),
    (re.compile(r"!\[[^\]]*\]\([^)]*\)"), " "),
    (re.compile(r"\[([^\]]*)\]\([^)]*\)"), r"\1"),
    (re.compile(r"<[^>\n]+>"), " "),
    (re.compile(r"https?://\S+", re.I), " "),
    (re.compile(r"^\s{0,3}#{1,6}\s*", re.M), ""),
    (re.compile(r"^\s{0,3}>\s?", re.M), ""),
    (re.compile(r"^\s*[-*+]\s+", re.M), ""),
    (re.compile(r"^\s*\d+[.)]\s+", re.M), ""),
    (re.compile(r"^\s*(?:\*\s*){3,}$", re.M), " "),
    (re.compile(r"^\s*(?:-\s*){3,}$", re.M), " "),
    (re.compile(r"^\s*(?:_\s*){3,}$", re.M), " "),
    (re.compile(r"(\*\*|__|~~)(.+?)\1", re.S), r"\2"),
    (re.compile(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])", re.S), r"\1"),
    (re.compile(r"(?<!\w)_(?!\s)(.+?)(?<!\s)_(?!\w)", re.S), r"\1"),
)
_ZERO_WIDTH_RE = re.compile(r"[\u200b-\u200f\u202a-\u202e\u2060\ufeff]")
_WHITESPACE_RE = re.compile(r"\s+")
_TABLE_PIPE_RE = re.compile(r"\s*\|\s*")

_PS_LOCK = threading.RLock()
_PS_EXE: str | None = None

_VOICES_LOCK = threading.RLock()
_VOICES_CACHE: list[dict] = []
_VOICES_TS = 0.0


def _num(value, default: float) -> float:
    try:
        result = float(value)
    except (TypeError, ValueError):
        return default
    if not math.isfinite(result):
        return default
    return result


def _cfg(path: str, default):
    """读取 ``global_base.config``，任何异常都退回默认值。"""
    try:
        value = config.get(path, default)
    except Exception:
        return default
    return default if value is None else value


def _cfg_bool(path: str, default: bool) -> bool:
    value = _cfg(path, default)
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    if isinstance(value, str):
        return value.strip().lower() in ("1", "true", "yes", "on", "enabled")
    return bool(value)


def _cfg_number(path: str, default: float) -> float:
    return _num(_cfg(path, default), float(default))


def _cfg_str(path: str, default: str = "") -> str:
    value = _cfg(path, default)
    return "" if value is None else str(value)


def clean_text(text: str, max_chars: int = MAX_TEXT_CHARS) -> str:
    """清洗 TTS 文本：去掉 markdown 符号、零宽字符与多余空白，超长截断。

    中文引号（“”‘’「」）与中文标点会原样保留。
    """
    if not text:
        return ""
    result = str(text)
    result = _ZERO_WIDTH_RE.sub("", result)
    result = result.replace("\r\n", "\n").replace("\r", "\n")
    for pattern, replacement in _MARKDOWN_SUBS:
        result = pattern.sub(replacement, result)
    result = _TABLE_PIPE_RE.sub(" ", result)
    result = _WHITESPACE_RE.sub(" ", result).strip()
    if max_chars and max_chars > 0 and len(result) > max_chars:
        result = result[:max_chars].rstrip()
    return result


def _sapi_rate(rate: float) -> int:
    """把语速倍率（1.0 为正常）映射到 SAPI 的 -10..10 整数。"""
    value = min(max(_num(rate, 1.0), 0.25), 4.0)
    mapped = int(round(6.0 * math.log2(value)))
    return max(-10, min(10, mapped))


def _sapi_volume(volume: float) -> int:
    """把 0..1 音量映射到 SAPI 的 0..100。"""
    value = min(max(_num(volume, 0.9), 0.0), 1.0)
    return int(round(value * 100))


def _wav_info(path: str | Path) -> dict | None:
    """读取 WAV 基本信息；失败返回 None。"""
    try:
        with wave.open(str(path), "rb") as wav:
            frames = wav.getnframes()
            sample_rate = wav.getframerate()
            duration = (frames / sample_rate) if sample_rate > 0 else 0.0
            return {
                "frames": frames,
                "sample_rate": sample_rate,
                "channels": wav.getnchannels(),
                "sample_width": wav.getsampwidth(),
                "duration": round(duration, 3),
            }
    except Exception:
        return None


def _decode_output(raw: bytes) -> str:
    if not raw:
        return ""
    for encoding in ("utf-8-sig", "gbk", "latin-1"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", "replace")


_CLIXML_RE = re.compile(r"#<\s*CLIXML.*", re.S | re.I)
_XML_TAG_RE = re.compile(r"<[^<\n]{1,400}>")
_EXC_WRAP_RE = re.compile(
    r'(?:Exception calling\s+"[^"]*"\s+with\s+"?\d+"?\s+argument\(s\)\s*:'
    r'|MethodInvocationException\s*:'
    r'|RuntimeException\s*:'
    r'|CimException\s*:)',
    re.I,
)
_WS_ANY_RE = re.compile(r"\s+")
_VOICE_SECURITY_HINTS = (
    "未安装语音",
    "没有当前安全设置",
    "no voice installed",
    "current security setting",
    "security setting",
)


def _clean_ps_error(raw: str, prefix: str | None = None) -> str:
    """把 PowerShell/CLIXML 错误压缩成一行、≤200 字的可读信息。"""
    text = str(raw or "").replace("\r", "\n")
    text = _CLIXML_RE.sub("", text)
    marker = text.find("TTS_ERROR:")
    if marker >= 0:
        text = text[marker + len("TTS_ERROR:") :]
    text = _XML_TAG_RE.sub(" ", text)
    text = _EXC_WRAP_RE.sub(" ", text)
    text = text.replace("&quot;", '"').replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    text = lines[0] if lines else ""
    text = _WS_ANY_RE.sub(" ", text).strip().strip('"').strip()
    lowered = text.lower()
    if any(hint in lowered or hint in text for hint in _VOICE_SECURITY_HINTS):
        return "sapi unavailable: 系统上未安装语音（进程无可用 SAPI 语音令牌）"
    if "0x80045040" in lowered:
        return "sapi unavailable: SAPI COM 无可用语音令牌 (0x80045040)"
    if "system.speech unavailable" in lowered:
        return "sapi unavailable: System.Speech 不可用"
    if text.startswith("Exception calling") or "Exception calling" in text:
        text = text.split(":", 1)[-1].strip()
    if not text:
        text = "unknown error"
    if prefix is None:
        prefix = "sapi error"
    return f"{prefix}: {text}"[:160]


def _summarize_errors(errors: list[tuple[str, str]]) -> str:
    """从多次尝试的错误里挑一条最有信息量的（优先语音不可用）。"""
    for label, message in errors:
        if "unavailable" in message:
            return message[:160]
    if errors:
        label, message = errors[-1]
        return message[:160]
    return "sapi unavailable: unknown error"


def _is_voice_token_error(message: str) -> bool:
    """是否为“进程拿不到 SAPI 语音令牌”类错误（同类技术无需再试 STA 变体）。"""
    lowered = str(message or "").lower()
    return "unavailable" in lowered or "0x80045040" in lowered


def _cached_failure() -> str:
    """返回短期缓存的不可用错误（避免每次 404 都跑 4 次 PowerShell）。"""
    with _FAILURE_LOCK:
        if _FAILURE_ERROR and time.time() < _FAILURE_UNTIL:
            return _FAILURE_ERROR
    return ""


def _remember_failure(error: str) -> None:
    global _FAILURE_UNTIL, _FAILURE_ERROR
    with _FAILURE_LOCK:
        if "unavailable" in str(error).lower():
            _FAILURE_ERROR = str(error)[:160]
            _FAILURE_UNTIL = time.time() + _FAILURE_TTL
        else:
            _FAILURE_ERROR = ""
            _FAILURE_UNTIL = 0.0


def _clear_failure() -> None:
    global _FAILURE_UNTIL, _FAILURE_ERROR
    with _FAILURE_LOCK:
        _FAILURE_ERROR = ""
        _FAILURE_UNTIL = 0.0


def _find_powershell() -> str | None:
    """定位 Windows PowerShell（优先 5.1，System.Speech 最稳定）。"""
    global _PS_EXE
    with _PS_LOCK:
        if _PS_EXE and os.path.isfile(_PS_EXE):
            return _PS_EXE
        for name in ("powershell.exe", "powershell"):
            found = shutil.which(name)
            if found:
                _PS_EXE = found
                return found
        system_root = os.environ.get("SystemRoot") or r"C:\Windows"
        for rel in (
            r"System32\WindowsPowerShell\v1.0\powershell.exe",
            r"SysWOW64\WindowsPowerShell\v1.0\powershell.exe",
        ):
            candidate = Path(system_root) / rel
            if candidate.is_file():
                _PS_EXE = str(candidate)
                return _PS_EXE
        for name in ("pwsh.exe", "pwsh"):
            found = shutil.which(name)
            if found:
                _PS_EXE = found
                return found
        return None


def _run_powershell(
    script: str,
    env_extra: dict | None = None,
    timeout: float = DEFAULT_TIMEOUT,
    sta: bool = False,
) -> tuple[int, str, str]:
    """执行 ``-EncodedCommand`` PowerShell 脚本，返回 (returncode, stdout, stderr)。

    ``sta=True`` 时以 ``-Sta`` 单线程套间启动，某些 SAPI/COM 语音令牌在 STA
    下可正常访问（也用于排查非交互会话的兼容问题）。
    """
    executable = _find_powershell()
    if not executable:
        raise RuntimeError("PowerShell not found; SAPI TTS unavailable")
    encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
    command = [
        executable,
        "-NoLogo",
        "-NoProfile",
        "-NonInteractive",
        "-ExecutionPolicy",
        "Bypass",
    ]
    if sta:
        command.append("-Sta")
    command.extend(["-EncodedCommand", encoded])
    env = os.environ.copy()
    if env_extra:
        env.update({str(k): str(v) for k, v in env_extra.items()})
    kwargs: dict = {}
    if os.name == "nt" and hasattr(subprocess, "CREATE_NO_WINDOW"):
        kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
    completed = subprocess.run(
        command,
        capture_output=True,
        timeout=max(5.0, float(timeout)),
        env=env,
        **kwargs,
    )
    return completed.returncode, _decode_output(completed.stdout), _decode_output(completed.stderr)


# --------------------------------------------------------------------------
# 音色枚举（结果缓存）
# --------------------------------------------------------------------------
def _query_voices() -> list[dict]:
    try:
        returncode, stdout, stderr = _run_powershell(PS_SCRIPT_VOICES, timeout=45.0)
    except Exception as exc:
        log.warning(f"TTS list_voices failed: {type(exc).__name__}")
        return []
    if returncode != 0:
        log.warning(f"TTS list_voices unavailable: {_clean_ps_error(stderr or stdout)}")
        return []
    raw = stdout.strip()
    if not raw:
        return []
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        start, end = raw.find("["), raw.rfind("]")
        if start < 0 or end <= start:
            log.warning(f"TTS list_voices returned non-JSON: {_clean_ps_error(raw)}")
            return []
        try:
            data = json.loads(raw[start : end + 1])
        except Exception:
            log.warning(f"TTS list_voices JSON parse failed: {_clean_ps_error(raw)}")
            return []
    if isinstance(data, dict):
        data = [data]
    voices: list[dict] = []
    for item in data if isinstance(data, list) else []:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "").strip()
        if not name:
            continue
        voices.append(
            {
                "name": name,
                "culture": str(item.get("culture") or "").strip(),
                "gender": str(item.get("gender") or "").strip(),
            }
        )
    # 中文音色优先，其余按名称排序，便于默认选择
    voices.sort(
        key=lambda v: (
            0 if v["culture"].lower().startswith("zh") else 1,
            v["name"].lower(),
        )
    )
    return voices


def list_voices(force_refresh: bool = False) -> list[dict]:
    """枚举系统 SAPI 音色：``[{"name","culture","gender"}, ...]``。

    结果在进程内缓存 300 秒；``force_refresh=True`` 可强制刷新。
    """
    global _VOICES_CACHE, _VOICES_TS
    now = time.time()
    with _VOICES_LOCK:
        if not force_refresh and _VOICES_CACHE and (now - _VOICES_TS) < VOICE_CACHE_TTL:
            return [dict(v) for v in _VOICES_CACHE]
    voices = _query_voices()
    with _VOICES_LOCK:
        if voices:
            _VOICES_CACHE = voices
            _VOICES_TS = time.time()
        elif _VOICES_CACHE:
            voices = [dict(v) for v in _VOICES_CACHE]
    return [dict(v) for v in voices]


# --------------------------------------------------------------------------
# 引擎
# --------------------------------------------------------------------------
class TTSEngine:
    """SAPI 语音合成引擎（纯标准库，WAV 输出 + 磁盘缓存）。"""

    engine_name = ENGINE_NAME

    def __init__(
        self,
        cache_dir: str | Path | None = None,
        max_mb: float | None = None,
        timeout: float = DEFAULT_TIMEOUT,
        cache: VoiceCache | None = None,
    ):
        self.timeout = max(10.0, _num(timeout, DEFAULT_TIMEOUT))
        configured_mb = _cfg_number("tts.max_cache_mb", 200.0)
        effective_mb = configured_mb if max_mb is None else _num(max_mb, configured_mb)
        if cache is not None:
            self.cache = cache
        elif cache_dir is not None:
            self.cache = VoiceCache(cache_dir, effective_mb)
        else:
            self.cache = get_cache(None, effective_mb)
        self.cache_dir = self.cache.root
        self._lock = threading.RLock()

    # ------------------------------------------------------------------ 配置
    @property
    def enabled(self) -> bool:
        return _cfg_bool("tts.enabled", True)

    def is_available(self) -> bool:
        """PowerShell + SAPI 是否可用（至少存在一个音色或默认合成音色）。"""
        if _find_powershell() is None:
            return False
        try:
            return bool(self.list_voices())
        except Exception:
            return False

    def list_voices(self, force_refresh: bool = False) -> list[dict]:
        return list_voices(force_refresh=force_refresh)

    # ------------------------------------------------------------------ 音色
    def _resolve_voice(self, requested: str) -> str:
        """把用户音色（全名/片段/语言）解析为已安装音色的完整名称。"""
        voices = self.list_voices()
        req = (requested or "").strip()
        if not voices:
            # 枚举失败时把原始请求交给 SAPI 尝试，总比空着好
            return req
        if req:
            lower = req.lower()
            for voice in voices:
                if voice["name"].lower() == lower:
                    return voice["name"]
            for voice in voices:
                if lower in voice["name"].lower():
                    return voice["name"]
            for voice in voices:
                culture = voice["culture"].lower()
                if culture == lower or lower in culture:
                    return voice["name"]
            return ""
        for voice in voices:
            if voice["culture"].lower().startswith("zh"):
                return voice["name"]
        return voices[0]["name"]

    # ------------------------------------------------------------------ 合成
    def synthesize(
        self,
        text: str,
        voice: str = "",
        rate: float = 1.0,
        volume: float = 0.9,
    ) -> dict:
        """把文本合成为 WAV 文件并返回结果字典。

        成功：``{"ok": True, "path": ..., "voice": ..., "duration": 秒,
        "cached": bool, "engine": "sapi"}``；失败：``{"ok": False, "error": ...}``。

        说明：``rate``/``volume`` 使用与配置默认值相同的哨兵值（1.0 / 0.9），
        传入默认值时采用 ``tts.rate`` / ``tts.volume`` 配置；显式传其它值则覆盖配置。
        """
        try:
            if not self.enabled:
                return {"ok": False, "error": "tts disabled"}
            cleaned = clean_text(text)
            if not cleaned:
                return {"ok": False, "error": "empty text after cleaning"}

            requested_voice = str(voice or "").strip() or _cfg_str("tts.voice", "")
            resolved_voice = self._resolve_voice(requested_voice)

            if rate is None or abs(_num(rate, 1.0) - 1.0) < 1e-9:
                rate = _cfg_number("tts.rate", 1.0)
            if volume is None or abs(_num(volume, 0.9) - 0.9) < 1e-9:
                volume = _cfg_number("tts.volume", 0.9)
            rate = _num(rate, 1.0)
            volume = min(max(_num(volume, 0.9), 0.0), 1.0)

            key = make_key(cleaned, resolved_voice, rate, volume)
            cache_on = _cfg_bool("tts.cache", True)
            if cache_on:
                hit = self.cache.get(key)
                result = self._cached_result(hit, resolved_voice, key)
                if result is not None:
                    return result

            with self._lock:
                if cache_on:
                    hit = self.cache.get(key)
                    result = self._cached_result(hit, resolved_voice, key)
                    if result is not None:
                        return result
                # 缓存未命中才短时短路：已有缓存音频不受 SAPI 不可用影响
                cached_error = _cached_failure()
                if cached_error:
                    return {"ok": False, "error": cached_error}
                target = self.cache.path_for(key)
                ok, error, synth_voice = self._synthesize_to_wav(
                    cleaned, target, resolved_voice, rate, volume
                )
                if not ok:
                    _remember_failure(error)
                    log.warning(f"TTS 不可用: {str(error)[:160]}")
                    return {"ok": False, "error": str(error)[:160]}

                info = _wav_info(target) or {}
                duration = round(_num(info.get("duration"), 0.0), 3)
                actual_voice = synth_voice or resolved_voice
                _clear_failure()
                if cache_on:
                    try:
                        self.cache.put(
                            key,
                            {
                                "text": cleaned,
                                "path": str(target),
                                "voice": actual_voice,
                                "rate": rate,
                                "volume": volume,
                                "duration": duration,
                                "engine": ENGINE_NAME,
                                "created_at": time.time(),
                            },
                        )
                        max_mb = _cfg_number("tts.max_cache_mb", 200.0)
                        if max_mb > 0:
                            self.cache.cleanup(max_mb)
                    except Exception as exc:
                        log.warning(f"TTS cache write failed: {type(exc).__name__}: {exc}")
                log.info(
                    f"TTS synthesized: chars={len(cleaned)} voice={actual_voice or 'default'} "
                    f"duration={duration}s cached=False key={key[:10]}"
                )
                return {
                    "ok": True,
                    "path": str(target),
                    "voice": actual_voice,
                    "duration": duration,
                    "cached": False,
                    "engine": ENGINE_NAME,
                }
        except Exception as exc:
            log.warning(f"TTS 合成异常: {type(exc).__name__}: {str(exc)[:120]}")
            return {"ok": False, "error": _clean_ps_error(f"{type(exc).__name__}: {exc}")[:160]}

    def _cached_result(self, hit: dict | None, resolved_voice: str, key: str) -> dict | None:
        if not hit:
            return None
        path = str(hit.get("path") or "")
        if not path or not os.path.isfile(path):
            return None
        duration = _num(hit.get("duration"), 0.0)
        if duration <= 0:
            info = _wav_info(path) or {}
            duration = _num(info.get("duration"), 0.0)
        log.info(f"TTS cache hit: key={key[:10]} voice={hit.get('voice') or resolved_voice}")
        return {
            "ok": True,
            "path": path,
            "voice": str(hit.get("voice") or resolved_voice),
            "duration": round(duration, 3),
            "cached": True,
            "engine": ENGINE_NAME,
        }

    def _synthesize_to_wav(
        self,
        text: str,
        target: Path,
        voice_name: str,
        rate: float,
        volume: float,
    ) -> tuple[bool, str, str]:
        """调用 PowerShell/SAPI 合成到 ``target``；成功返回 (True, "", voice)。

        依次尝试：System.Speech -> System.Speech(-Sta) -> SAPI COM ->
        SAPI COM(-Sta)，全部失败才返回错误（合并为一行、≤200 字）。
        """
        target = Path(target)
        target.parent.mkdir(parents=True, exist_ok=True)
        text_file = ""
        active_part: Path | None = None

        def _remove_quietly(path: Path | None) -> None:
            if path is None:
                return
            try:
                path.unlink()
            except OSError:
                pass

        try:
            fd, text_file = tempfile.mkstemp(
                prefix="color_tts_", suffix=".txt", dir=str(target.parent)
            )
            with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
                handle.write(text)
            env_extra = {
                "COLOR_TTS_TEXT": text_file,
                "COLOR_TTS_OUT": "",
                "COLOR_TTS_VOICE": voice_name or "",
                "COLOR_TTS_RATE": str(_sapi_rate(rate)),
                "COLOR_TTS_VOLUME": str(_sapi_volume(volume)),
            }
            errors: list[tuple[str, str]] = []
            previous_script: str | None = None
            previous_error = ""
            for label, script, sta in _SYNTH_ATTEMPTS:
                # 同一技术已确认是语音令牌问题时，跳过其 STA 变体以省时
                if (
                    previous_script is script
                    and previous_error
                    and _is_voice_token_error(previous_error)
                ):
                    continue
                active_part = target.with_name(
                    f".{target.stem}.{uuid.uuid4().hex[:10]}.part.wav"
                )
                env_extra["COLOR_TTS_OUT"] = str(active_part)
                try:
                    returncode, stdout, stderr = _run_powershell(
                        script, env_extra, timeout=self.timeout, sta=sta
                    )
                except subprocess.TimeoutExpired:
                    _remove_quietly(active_part)
                    return False, f"sapi error: {label} timeout after {self.timeout:.0f}s", voice_name
                if returncode != 0:
                    message = _clean_ps_error(stderr or stdout)
                    errors.append((label, message))
                    previous_script, previous_error = script, message
                    _remove_quietly(active_part)
                    active_part = None
                    continue
                size = 0
                if active_part.is_file():
                    try:
                        size = active_part.stat().st_size
                    except OSError:
                        size = 0
                if size <= 0:
                    message = f"sapi error: {label} produced empty wav"
                    errors.append((label, message))
                    previous_script, previous_error = script, message
                    _remove_quietly(active_part)
                    active_part = None
                    continue
                os.replace(active_part, target)
                active_part = None
                if errors:
                    log.info(
                        f"TTS fallback succeeded via {label} after "
                        f"{len(errors)} failed attempt(s)"
                    )
                return True, "", voice_name
            return False, _summarize_errors(errors), voice_name
        except FileNotFoundError as exc:
            return False, _clean_ps_error(f"powershell not found: {exc}", "sapi unavailable"), voice_name
        except Exception as exc:
            return False, _clean_ps_error(f"{type(exc).__name__}: {exc}", "sapi error"), voice_name
        finally:
            if text_file:
                try:
                    os.remove(text_file)
                except OSError:
                    pass
            _remove_quietly(active_part)

    # ------------------------------------------------------------------ 其它
    def cache_stats(self) -> dict:
        return self.cache.stats()

    def cleanup(self, max_mb: float | None = None) -> dict:
        limit = _cfg_number("tts.max_cache_mb", 200.0) if max_mb is None else max_mb
        return self.cache.cleanup(limit)


# --------------------------------------------------------------------------
# 进程级便捷单例
# --------------------------------------------------------------------------
_ENGINE_LOCK = threading.RLock()
_ENGINE: TTSEngine | None = None


def get_engine() -> TTSEngine:
    """返回进程内共享的 ``TTSEngine`` 实例。"""
    global _ENGINE
    with _ENGINE_LOCK:
        if _ENGINE is None:
            _ENGINE = TTSEngine()
        return _ENGINE


def synthesize(text: str, voice: str = "", rate: float = 1.0, volume: float = 0.9) -> dict:
    """``TTSEngine.synthesize`` 的模块级便捷入口。"""
    return get_engine().synthesize(text, voice=voice, rate=rate, volume=volume)


def is_available() -> bool:
    """SAPI 语音合成是否可用。"""
    return get_engine().is_available()


__all__ = [
    "CACHE_DIR",
    "ENGINE_NAME",
    "MAX_TEXT_CHARS",
    "TTSEngine",
    "clean_text",
    "get_engine",
    "is_available",
    "list_voices",
    "synthesize",
]
