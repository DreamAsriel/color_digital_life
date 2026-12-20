"""重置生命状态（谨慎）。用法：python scripts/state_reset.py --yes"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


def main() -> int:
    if "--yes" not in sys.argv:
        print("这会重置精力/饥饿/情绪与睡眠状态。确认请加 --yes")
        return 1
    from global_base.utils import file_io
    from life_state_flow.energy_emotion_flow import LifeState
    path = file_io.ROOT / "data" / "state_snapshot" / "live_state.json"
    if path.exists():
        path.unlink()
        print("已删除旧快照")
    state = LifeState()
    print("状态已重置:", state.awake_summary())
    return 0


if __name__ == "__main__":
    sys.exit(main())
