"""语音合成结果缓存。

缓存文件位于 ``data/cache/tts/<key>.wav``，索引位于
``data/cache/tts/index.json``。索引记录文本摘要、文件名、创建时间、大小、
命中次数与最后命中时间，用于 ``cleanup`` 淘汰（LRU）。

所有公开方法均线程安全（``threading.RLock``）；索引使用临时文件 +
``os.replace`` 原子写入，避免进程崩溃时留下半个 JSON。
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import tempfile
import threading
import time
from pathlib import Path

from global_base.observability.logger_core import log
from global_base.utils import file_io

ROOT = file_io.ROOT
DEFAULT_DIR = ROOT / "data" / "cache" / "tts"
INDEX_NAME = "index.json"

#: 缓存索引格式版本，升级时可用于迁移。
CACHE_VERSION = 1


def _num(value, default: float = 0.0) -> float:
    """把任意值安全地转换为有限 float。"""
    try:
        result = float(value)
    except (TypeError, ValueError):
        return default
    if not math.isfinite(result):
        return default
    return result


def _fmt_number(value, default: float = 1.0) -> str:
    """把速率/音量格式化为稳定字符串，保证 key 可复现。"""
    return f"{_num(value, default):.4f}"


def make_key(text: str, voice: str = "", rate: float = 1.0, volume: float = 0.9) -> str:
    """计算缓存 key：``sha1(text|voice|rate|volume)``。

    ``text`` 由调用方传入已清洗文本；速率/音量做定点格式化，避免
    ``1`` 与 ``1.0`` 生成不同 key。
    """
    raw = "|".join(
        [
            str(text or ""),
            str(voice or ""),
            _fmt_number(rate, 1.0),
            _fmt_number(volume, 0.9),
        ]
    )
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()


class VoiceCache:
    """线程安全的 WAV 语音缓存。"""

    def __init__(self, root: str | Path | None = None, max_mb: float = 200):
        self.root = Path(root) if root is not None else DEFAULT_DIR
        self.index_path = self.root / INDEX_NAME
        self.max_mb = max(0.0, _num(max_mb, 200.0))
        self._lock = threading.RLock()
        self._entries: dict[str, dict] = {}
        self._loaded = False
        try:
            self.root.mkdir(parents=True, exist_ok=True)
        except OSError as exc:  # 目录不可创建时仍允许对象存在，后续操作会返回失败
            log.warning(f"TTS cache dir unavailable: {self.root} ({exc})")

    # ------------------------------------------------------------------ 路径
    def _safe_name(self, key: str) -> str:
        raw = str(key or "")
        safe = "".join(ch for ch in raw if ch.isalnum() or ch in "-_")
        if not safe:
            safe = hashlib.sha1(raw.encode("utf-8", "replace")).hexdigest()
        return safe

    def path_for(self, key: str) -> Path:
        """返回 key 对应的 WAV 绝对路径（不检查是否存在）。"""
        return self.root / f"{self._safe_name(key)}.wav"

    def _entry_path(self, key: str, entry: dict) -> Path:
        name = Path(str(entry.get("file") or "")).name
        if not name:
            name = f"{self._safe_name(key)}.wav"
        return self.root / name

    def _next_stamp_locked(self) -> float:
        """生成严格递增的命中时间戳，避免系统时钟回拨破坏 LRU 顺序。"""
        newest = 0.0
        for entry in self._entries.values():
            newest = max(
                newest,
                _num(entry.get("last_hit"), 0.0),
                _num(entry.get("created_at"), 0.0),
            )
        return max(time.time(), newest + 1e-6)

    # ------------------------------------------------------------------ 索引
    def _ensure_loaded_locked(self) -> None:
        if self._loaded:
            return
        self._loaded = True
        try:
            data = json.loads(self.index_path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            self._entries = {}
            return
        except Exception as exc:
            log.warning(f"TTS cache index corrupted, reset: {self.index_path} ({exc})")
            self._entries = {}
            return
        entries = data.get("entries") if isinstance(data, dict) else None
        if isinstance(entries, dict):
            self._entries = {str(k): dict(v) for k, v in entries.items() if isinstance(v, dict)}
        else:
            self._entries = {}

    def _save_locked(self) -> None:
        payload = {"version": CACHE_VERSION, "entries": self._entries}
        tmp = ""
        try:
            self.root.mkdir(parents=True, exist_ok=True)
            fd, tmp = tempfile.mkstemp(dir=str(self.root), prefix=".index_", suffix=".tmp")
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(payload, fh, ensure_ascii=False, indent=1)
            os.replace(tmp, self.index_path)
            tmp = ""
        except Exception as exc:
            log.warning(f"TTS cache index write failed: {exc}")
        finally:
            if tmp and os.path.exists(tmp):
                try:
                    os.remove(tmp)
                except OSError:
                    pass

    # ------------------------------------------------------------------ 查询
    def get(self, key: str) -> dict | None:
        """读取缓存条目；命中时更新命中次数/最后命中时间并返回元数据（含 path）。

        文件丢失或为空时清理该条目并返回 ``None``。
        """
        key = str(key or "")
        if not key:
            return None
        with self._lock:
            self._ensure_loaded_locked()
            entry = self._entries.get(key)
            if not isinstance(entry, dict):
                return None
            path = self._entry_path(key, entry)
            try:
                size = path.stat().st_size
            except OSError:
                self._entries.pop(key, None)
                self._save_locked()
                return None
            if size <= 0:
                self._entries.pop(key, None)
                try:
                    path.unlink()
                except OSError:
                    pass
                self._save_locked()
                return None
            entry["size"] = int(size)
            entry["hit_count"] = int(_num(entry.get("hit_count"), 0)) + 1
            entry["last_hit"] = self._next_stamp_locked()
            self._save_locked()
            result = dict(entry)
            result["key"] = key
            result["path"] = str(path)
            return result

    def has(self, key: str) -> bool:
        """只检查是否存在且非空，不改变命中统计。"""
        key = str(key or "")
        if not key:
            return False
        with self._lock:
            self._ensure_loaded_locked()
            entry = self._entries.get(key)
            if not isinstance(entry, dict):
                return False
            try:
                return self._entry_path(key, entry).stat().st_size > 0
            except OSError:
                return False

    # ------------------------------------------------------------------ 写入
    def put(self, key: str, meta: dict | None = None) -> str:
        """登记一个已生成的 WAV 文件，返回其绝对路径。

        ``meta`` 可含 text（摘要）、file、size、voice、rate、volume、
        duration、engine、created_at 等；缺失字段使用旧条目或默认值。
        """
        key = str(key or "").strip()
        if not key:
            return ""
        info = dict(meta or {})
        with self._lock:
            self._ensure_loaded_locked()
            safe = self._safe_name(key)
            path = self.root / f"{safe}.wav"
            meta_path = info.get("path")
            if meta_path:
                candidate = Path(str(meta_path))
                try:
                    if candidate.parent.resolve() == self.root.resolve():
                        path = candidate
                    elif Path(str(info.get("file") or "")).name:
                        hint = self.root / Path(str(info.get("file"))).name
                        if hint.exists():
                            path = hint
                except OSError:
                    pass
            elif info.get("file"):
                hint = self.root / Path(str(info.get("file"))).name
                if hint.exists():
                    path = hint
            try:
                size = int(path.stat().st_size)
            except OSError:
                size = int(_num(info.get("size"), 0))
            now = time.time()
            old = self._entries.get(key) if isinstance(self._entries.get(key), dict) else {}
            text = str(info.get("text") or old.get("text") or "")[:80]
            entry = {
                "text": text,
                "file": path.name,
                "size": size,
                "created_at": _num(info.get("created_at"), _num(old.get("created_at"), now)),
                "last_hit": self._next_stamp_locked(),
                "hit_count": int(_num(info.get("hit_count"), _num(old.get("hit_count"), 0))),
                "voice": str(info.get("voice") or old.get("voice") or ""),
                "rate": _num(info.get("rate"), _num(old.get("rate"), 1.0)),
                "volume": _num(info.get("volume"), _num(old.get("volume"), 0.9)),
                "duration": _num(info.get("duration"), _num(old.get("duration"), 0.0)),
                "engine": str(info.get("engine") or old.get("engine") or "sapi"),
            }
            self._entries[key] = entry
            self._save_locked()
            return str(path)

    # ------------------------------------------------------------------ 维护
    def cleanup(self, max_mb: float = 200) -> dict:
        """按最后命中时间（LRU）淘汰，直到总大小不超过 ``max_mb``。

        ``max_mb <= 0`` 视为不淘汰（仅清理丢失文件的失效条目）。
        被音频播放占用的文件无法删除时跳过，不阻塞其余淘汰。
        """
        limit_mb = _num(max_mb, self.max_mb)
        if limit_mb < 0:
            limit_mb = 0.0
        limit_bytes = int(limit_mb * 1024 * 1024)
        with self._lock:
            self._ensure_loaded_locked()
            removed = 0
            failed = 0
            freed = 0
            changed = False
            total = 0
            # 先清理索引里指向已丢失文件的条目
            for key in list(self._entries.keys()):
                entry = self._entries[key]
                path = self._entry_path(key, entry)
                try:
                    size = path.stat().st_size
                except OSError:
                    self._entries.pop(key, None)
                    changed = True
                    continue
                if size <= 0:
                    self._entries.pop(key, None)
                    changed = True
                    try:
                        path.unlink()
                    except OSError:
                        pass
                    continue
                entry["size"] = int(size)
                total += size
            if limit_bytes > 0:
                ordered = sorted(
                    self._entries.items(),
                    key=lambda kv: (
                        _num(kv[1].get("last_hit"), 0.0),
                        _num(kv[1].get("created_at"), 0.0),
                    ),
                )
                for key, entry in ordered:
                    if total <= limit_bytes:
                        break
                    path = self._entry_path(key, entry)
                    try:
                        size = path.stat().st_size
                    except OSError:
                        size = int(_num(entry.get("size"), 0))
                    try:
                        path.unlink()
                    except FileNotFoundError:
                        pass
                    except OSError as exc:
                        failed += 1
                        log.warning(f"TTS cache evict failed: {path.name} ({exc})")
                        continue
                    self._entries.pop(key, None)
                    changed = True
                    removed += 1
                    freed += size
                    total = max(0, total - size)
            if changed:
                self._save_locked()
            return {
                "removed": removed,
                "failed": failed,
                "freed_bytes": freed,
                "freed_mb": round(freed / (1024 * 1024), 3),
                "total_bytes": total,
                "total_mb": round(total / (1024 * 1024), 3),
                "max_mb": limit_mb,
            }

    def stats(self) -> dict:
        """返回缓存统计信息（条目数、总大小、命中总数等）。"""
        with self._lock:
            self._ensure_loaded_locked()
            total = 0
            hits = 0
            hits_times: list[float] = []
            for key, entry in self._entries.items():
                try:
                    total += int(self._entry_path(key, entry).stat().st_size)
                except OSError:
                    pass
                hits += int(_num(entry.get("hit_count"), 0))
                hits_times.append(_num(entry.get("last_hit"), 0.0))
            return {
                "dir": str(self.root),
                "index": str(self.index_path),
                "count": len(self._entries),
                "total_bytes": total,
                "total_mb": round(total / (1024 * 1024), 3),
                "max_mb": self.max_mb,
                "total_hits": hits,
                "oldest_hit": min(hits_times) if hits_times else 0.0,
                "newest_hit": max(hits_times) if hits_times else 0.0,
            }

    def clear(self) -> dict:
        """删除所有缓存 WAV 与索引（保留目录）。"""
        with self._lock:
            self._ensure_loaded_locked()
            removed = 0
            for key, entry in list(self._entries.items()):
                try:
                    self._entry_path(key, entry).unlink()
                    removed += 1
                except OSError:
                    pass
            self._entries = {}
            self._save_locked()
            return {"removed": removed}


_DEFAULT_CACHE: VoiceCache | None = None
_DEFAULT_LOCK = threading.Lock()


def get_cache(root: str | Path | None = None, max_mb: float | None = None) -> VoiceCache:
    """返回进程内共享的默认缓存；传入 ``root`` 时返回独立缓存实例。"""
    global _DEFAULT_CACHE
    if root is not None:
        return VoiceCache(root, 200 if max_mb is None else max_mb)
    with _DEFAULT_LOCK:
        if _DEFAULT_CACHE is None:
            _DEFAULT_CACHE = VoiceCache(DEFAULT_DIR, 200 if max_mb is None else max_mb)
        elif max_mb is not None and max_mb > 0:
            _DEFAULT_CACHE.max_mb = float(max_mb)
        return _DEFAULT_CACHE


__all__ = [
    "DEFAULT_DIR",
    "INDEX_NAME",
    "VoiceCache",
    "get_cache",
    "make_key",
]
