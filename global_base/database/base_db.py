"""数据库基础层：轻量 JSON 集合存储（线程安全、原子写入、通用增删改查）。

设计目标：零外部依赖即可运行；如需切换 SQLite/向量库，只需替换本模块实现。
"""
from __future__ import annotations

import threading
import time
import uuid
from pathlib import Path

from ..utils import file_io

ROOT = file_io.ROOT
DB_DIR = ROOT / "data" / "db"


def _new_id(prefix: str = "") -> str:
    return f"{prefix}{uuid.uuid4().hex[:12]}"


class Collection:
    def __init__(self, name: str):
        self.name = name
        self.path = DB_DIR / f"{name}.json"
        self._lock = threading.RLock()
        self._items: list[dict] | None = None

    def _load(self) -> list[dict]:
        if self._items is None:
            data = file_io.read_json(self.path, [])
            self._items = data if isinstance(data, list) else []
        return self._items

    def all(self) -> list[dict]:
        with self._lock:
            return list(self._load())

    def get(self, item_id: str) -> dict | None:
        with self._lock:
            for it in self._load():
                if it.get("id") == item_id:
                    return dict(it)
        return None

    def insert(self, item: dict, prefix: str = "") -> dict:
        with self._lock:
            items = self._load()
            item = dict(item)
            item.setdefault("id", _new_id(prefix))
            item.setdefault("created_at", time.time())
            item.setdefault("updated_at", item["created_at"])
            items.append(item)
            self._flush()
            return dict(item)

    def update(self, item_id: str, patch: dict) -> dict | None:
        with self._lock:
            for it in self._load():
                if it.get("id") == item_id:
                    it.update(patch or {})
                    it["updated_at"] = time.time()
                    self._flush()
                    return dict(it)
        return None

    def delete(self, item_id: str) -> bool:
        with self._lock:
            items = self._load()
            for i, it in enumerate(items):
                if it.get("id") == item_id:
                    items.pop(i)
                    self._flush()
                    return True
        return False

    def find(self, **conds) -> list[dict]:
        out = []
        for it in self.all():
            if all(it.get(k) == v for k, v in conds.items()):
                out.append(it)
        return out

    def replace_all(self, items: list[dict]) -> None:
        with self._lock:
            self._items = list(items)
            self._flush()

    def _flush(self) -> None:
        file_io.ensure_dir(DB_DIR)
        file_io.write_json(self.path, self._items or [])


class BaseDB:
    def __init__(self):
        file_io.ensure_dir(DB_DIR)
        self._collections: dict[str, Collection] = {}
        self._lock = threading.RLock()
        self.kv_path = DB_DIR / "kv.json"
        self._kv = file_io.read_json(self.kv_path, {}) or {}

    def col(self, name: str) -> Collection:
        with self._lock:
            if name not in self._collections:
                self._collections[name] = Collection(name)
            return self._collections[name]

    def get_kv(self, key: str, default=None):
        return self._kv.get(key, default)

    def set_kv(self, key: str, value) -> None:
        with self._lock:
            self._kv[key] = value
            file_io.write_json(self.kv_path, self._kv)

    def stats(self) -> dict:
        out = {}
        for p in DB_DIR.glob("*.json"):
            try:
                out[p.stem] = p.stat().st_size
            except OSError:
                pass
        return out


db = BaseDB()
