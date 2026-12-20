"""ffmpeg 工具封装：探测、转码、抽封面。

优先使用项目内置 tools/ffmpeg（随包分发），其次回退到常见安装路径。
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

from . import file_io

ROOT = file_io.ROOT
BUNDLED = ROOT / "tools" / "ffmpeg"
FALLBACK_DIRS = [
    Path(r"D:\ffmpeg-n9.1-latest-win64-gpl-9.1\bin"),
    Path(r"C:\ffmpeg\bin"),
]

_cache: dict = {}


def find_ffmpeg() -> str | None:
    if _cache.get("ffmpeg"):
        return _cache["ffmpeg"]
    candidates = [BUNDLED / "ffmpeg.exe", BUNDLED / "ffmpeg"]
    for d in FALLBACK_DIRS:
        candidates.append(d / "ffmpeg.exe")
    found = shutil.which("ffmpeg")
    if found:
        candidates.append(Path(found))
    for c in candidates:
        if c and Path(c).is_file():
            _cache["ffmpeg"] = str(c)
            return str(c)
    return None


def find_ffprobe() -> str | None:
    if _cache.get("ffprobe"):
        return _cache["ffprobe"]
    candidates = [BUNDLED / "ffprobe.exe", BUNDLED / "ffprobe"]
    for d in FALLBACK_DIRS:
        candidates.append(d / "ffprobe.exe")
    found = shutil.which("ffprobe")
    if found:
        candidates.append(Path(found))
    for c in candidates:
        if c and Path(c).is_file():
            _cache["ffprobe"] = str(c)
            return str(c)
    return None


def available() -> bool:
    return bool(find_ffmpeg())


def version() -> str:
    exe = find_ffmpeg()
    if not exe:
        return ""
    try:
        out = subprocess.run([exe, "-version"], capture_output=True, text=True, timeout=8,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return (out.stdout or "").splitlines()[0][:120]
    except Exception:
        return ""


def probe(path: str | Path) -> dict:
    exe = find_ffprobe() or find_ffmpeg()
    if not exe or not Path(path).is_file():
        return {}
    try:
        out = subprocess.run(
            [exe, "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)],
            capture_output=True, text=True, timeout=30,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        data = json.loads(out.stdout or "{}")
        fmt = data.get("format", {}) or {}
        video = next((s for s in data.get("streams", []) if s.get("codec_type") == "video"), {})
        audio = next((s for s in data.get("streams", []) if s.get("codec_type") == "audio"), {})
        return {
            "duration": float(fmt.get("duration") or 0),
            "size": int(fmt.get("size") or 0),
            "width": int(video.get("width") or 0),
            "height": int(video.get("height") or 0),
            "vcodec": video.get("codec_name", ""),
            "acodec": audio.get("codec_name", ""),
            "bitrate": int(fmt.get("bit_rate") or 0),
        }
    except Exception:
        return {}


def transcode_for_share(src: str | Path, dst: str | Path | None = None,
                        max_height: int = 720, crf: int = 26) -> dict:
    """把视频转成体积更小、平台更容易接受的 mp4（h264 + aac）。"""
    exe = find_ffmpeg()
    if not exe:
        return {"ok": False, "error": "ffmpeg 不可用"}
    src = Path(src)
    if not src.is_file():
        return {"ok": False, "error": "源文件不存在"}
    dst = Path(dst) if dst else src.with_name(f"{src.stem}_share.mp4")
    file_io.ensure_dir(dst.parent)
    cmd = [exe, "-y", "-v", "error", "-i", str(src),
           "-vf", f"scale=-2:'min({max_height},ih)'",
           "-c:v", "libx264", "-preset", "veryfast", "-crf", str(crf),
           "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", str(dst)]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=600,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if proc.returncode != 0 or not dst.is_file():
            return {"ok": False, "error": (proc.stderr or "转码失败")[:300]}
        return {"ok": True, "path": str(dst), "size": dst.stat().st_size, "info": probe(dst)}
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": "转码超时"}


def cover(src: str | Path, dst: str | Path | None = None) -> dict:
    exe = find_ffmpeg()
    if not exe:
        return {"ok": False, "error": "ffmpeg 不可用"}
    src = Path(src)
    dst = Path(dst) if dst else src.with_suffix(".jpg")
    try:
        proc = subprocess.run([exe, "-y", "-v", "error", "-ss", "0.5", "-i", str(src),
                               "-frames:v", "1", "-q:v", "3", str(dst)],
                              capture_output=True, text=True, timeout=60,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if proc.returncode != 0 or not dst.is_file():
            return {"ok": False, "error": (proc.stderr or "抽帧失败")[:200]}
        return {"ok": True, "path": str(dst)}
    except Exception as exc:
        return {"ok": False, "error": str(exc)[:200]}


def status() -> dict:
    return {"available": available(), "ffmpeg": find_ffmpeg() or "", "ffprobe": find_ffprobe() or "",
            "version": version(), "bundled": str(BUNDLED)}
