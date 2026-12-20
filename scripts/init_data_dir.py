"""一键初始化 data 目录结构。"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

DIRS = ["data/personality", "data/memory", "data/learning", "data/state_snapshot", "data/env_event",
        "data/cache/tts", "data/cache/images", "data/logs", "data/db", "data/backups",
        "plugins", "static/css", "static/js"]


def main() -> int:
    for rel in DIRS:
        path = os.path.join(ROOT, rel)
        os.makedirs(path, exist_ok=True)
        print("ok", rel)
    from core_basic_capability import language_postproc
    print("人格文件:", [p["id"] for p in language_postproc.list_personas()])
    print("初始化完成")
    return 0


if __name__ == "__main__":
    sys.exit(main())
