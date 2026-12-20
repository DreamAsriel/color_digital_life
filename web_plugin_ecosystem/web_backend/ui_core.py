"""UI 核心骨架：静态资源服务与 SPA 入口。"""
from __future__ import annotations

import mimetypes
from pathlib import Path

from global_base.utils import file_io

ROOT = file_io.ROOT
STATIC = ROOT / "static"
CACHE = ROOT / "data" / "cache"


def resolve(path: str) -> tuple[bytes, str, int]:
    if path in ("/", "", "/index.html", "/index.htm"):
        return _read(STATIC / "index.html", "text/html; charset=utf-8")
    if path.startswith("/cache/"):
        rel = path[len("/cache/"):]
        return _read(CACHE / rel.lstrip("/"), None)
    if path.startswith("/static/"):
        rel = path[len("/static/"):]
        return _read(STATIC / rel, None)
    target = (STATIC / path.lstrip("/")).resolve()
    try:
        target.relative_to(STATIC.resolve())
    except ValueError:
        return b"forbidden", "text/plain; charset=utf-8", 403
    if target.exists() and target.is_file():
        return _read(target, None)
    # SPA 回退
    return _read(STATIC / "index.html", "text/html; charset=utf-8")


def _read(path: Path, content_type: str | None) -> tuple[bytes, str, int]:
    try:
        data = path.read_bytes()
    except OSError:
        return b"not found", "text/plain; charset=utf-8", 404
    if not content_type:
        content_type = mimetypes.guess_type(str(path))[0] or "application/octet-stream"
        if path.suffix == ".js":
            content_type = "text/javascript; charset=utf-8"
        if path.suffix == ".css":
            content_type = "text/css; charset=utf-8"
        if path.suffix in (".svg",):
            content_type = "image/svg+xml"
    return data, content_type, 200
