"""数据库初始化：建立集合与默认键值。"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

COLLECTIONS = ["memories", "memory_archive", "knowledge", "conversations", "thoughts", "diaries",
               "dreams", "artworks", "outbox", "sleep_inbox", "identities", "relations", "snapshots",
               "env_events", "env_snapshots", "state_timeline", "platform_messages", "platform_events",
               "platform_actions", "backups"]


def main() -> int:
    from global_base.database.base_db import db
    for name in COLLECTIONS:
        col = db.col(name)
        col.replace_all(col.all())
        print("ok", name, len(col.all()))
    if not db.get_kv("think_settings"):
        db.set_kv("think_settings", {"depth": 2, "subconscious": True, "mode": "auto"})
    print("数据库初始化完成")
    return 0


if __name__ == "__main__":
    sys.exit(main())
