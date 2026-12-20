"""手动触发一次备份。"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


def main() -> int:
    from global_base import backup_recovery
    meta = backup_recovery.create("手动备份（脚本）")
    print(f"备份完成: {meta['name']}  {meta['size'] / 1024 / 1024:.2f} MB  {meta['files']} 个文件")
    return 0


if __name__ == "__main__":
    sys.exit(main())
