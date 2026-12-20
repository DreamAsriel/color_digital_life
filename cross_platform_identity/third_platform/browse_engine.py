"""短视频平台浏览引擎：按时间窗/次数/停留时长自动刷，打分后决定点赞、评论、投币与分享。

所有动作都会写入 platform_actions（含 simulated 标记），UI 可查。
真实/演示模式由各适配器决定：B 站登录后为真实操作；抖音需 Cookie+签名服务，否则演示。
"""
from __future__ import annotations

import random
import threading
import time

from global_base.config import config
from global_base.database.base_db import db
from global_base.event_bus import bus
from global_base.events import EV_EXTERNAL
from global_base.observability.logger_core import log
from global_base.utils import time_utils

from . import bilibili, douyin, onebot_v11, qq_wechat

PLATFORMS = ("douyin", "bilibili")
DEFAULTS = {
    "windows": ["12:00-13:30", "19:00-22:30"],
    "per_session": 6,
    "daily_max": 30,
    "dwell_min": 8,
    "dwell_max": 25,
    "like_prob": 0.45,
    "comment_prob": 0.15,
    "comment_at_prob": 0.05,
    "coin_prob": 0.2,
    "aggressiveness": "适中",
    "action_interval_min": 40,
    "action_interval_max": 120,
}
SHARE_DEFAULTS = {
    "target": "douyin_private",   # douyin_private | qq | wechat | both | all
    "owner_id": "",
    "friend_ids": "",
    "qq_number": "",
    "wxid": "",
    "mode": "适中",                # 积极 / 适中 / 少分享
    "send_video": False,          # 是否下载视频并用 ffmpeg 转码后发送文件
    "recipients": "owner",        # 抖音私信接收人：owner | friends | both
}
COMMENTS = [
    "这个镜头好舒服，收藏了。",
    "看饿了……现在就想出门吃。",
    "好治愈，今天的心情被接住了。",
    "猫猫也太乖了吧。",
    "这个我明天就试试。",
    "雨天的氛围感拿捏住了。",
    "虽然很简单，但看着很开心。",
]
NEGATIVE = ["广告", "带货", "震惊", "标题党", "抽奖", "点击链接", "优惠券"]
POSITIVE = ["治愈", "日常", "猫", "美食", "手作", "雨", "夜", "咖啡", "山", "旧", "妈妈", "朋友", "第一次"]

_lock = threading.RLock()
_running: set[str] = set()


def browse_cfg(platform: str) -> dict:
    raw = (config.get(f"platforms.{platform}", {}) or {}).get("browse", {}) or {}
    out = dict(DEFAULTS)
    out.update({k: v for k, v in raw.items() if v is not None})
    return out


def share_cfg(platform: str) -> dict:
    raw = (config.get(f"platforms.{platform}", {}) or {}).get("share", {}) or {}
    out = dict(SHARE_DEFAULTS)
    out.update({k: v for k, v in raw.items() if v is not None})
    return out


def state() -> dict:
    return db.get_kv("browse_state") or {}


def _save_state(data: dict) -> None:
    db.set_kv("browse_state", data)


def _today_state(platform: str) -> dict:
    all_state = state()
    entry = all_state.get(platform) or {}
    if entry.get("date") != time_utils.today():
        entry = {"date": time_utils.today(), "count": 0, "last_action": 0, "last_session": 0, "sessions": 0}
        all_state[platform] = entry
        _save_state(all_state)
    return entry


def daily_used(platform: str) -> int:
    return int(_today_state(platform).get("count", 0))


def in_window(now: time.struct_time, windows: list[str]) -> bool:
    minutes = now.tm_hour * 60 + now.tm_min
    for w in windows or []:
        try:
            start, end = str(w).split("-")
            sh, sm = [int(x) for x in start.strip().split(":")]
            eh, em = [int(x) for x in end.strip().split(":")]
        except Exception:
            continue
        s, e = sh * 60 + sm, eh * 60 + em
        if s <= e and s <= minutes <= e:
            return True
        if s > e and (minutes >= s or minutes <= e):
            return True
    return False


def can_run(platform: str, now: time.struct_time | None = None) -> tuple[bool, str]:
    now = now or time.localtime()
    c = browse_cfg(platform)
    if not (config.get(f"platforms.{platform}.enabled")):
        return False, "未启用"
    if platform in _running:
        return False, "正在执行本轮"
    if not in_window(now, c.get("windows") or []):
        return False, "不在配置的时间段"
    st = _today_state(platform)
    if int(st.get("count", 0)) >= int(c.get("daily_max", 30)):
        return False, "已达今日上限"
    if time.time() - float(st.get("last_session", 0)) < 60:
        return False, "距上次开始不足 1 分钟"
    return True, ""


def score(item: dict) -> float:
    """视频打分 0~1：互动率、时长、标题情绪/关键词。"""
    stats = item.get("stats") or {}
    view = max(1, int(stats.get("view", 0) or 0))
    like = int(stats.get("like", 0) or 0)
    comment = int(stats.get("comment", 0) or 0)
    ratio = min(1.0, like / view * 8) * 0.45
    cmt = min(1.0, comment / view * 60) * 0.15
    dur = int(item.get("duration", 0) or 0)
    fit = 0.25 if 8 <= dur <= 180 else 0.08
    title = (item.get("title", "") + item.get("desc", ""))
    pos = sum(1 for w in POSITIVE if w in title)
    neg = sum(1 for w in NEGATIVE if w in title)
    mood = max(0.0, min(0.25, pos * 0.06 - neg * 0.12))
    return round(max(0.0, min(1.0, ratio + cmt + fit + mood)), 3)


def share_threshold(mode: str) -> float:
    return {"积极": 0.42, "适中": 0.62, "少分享": 0.82}.get(mode, 0.62)


def _record(platform: str, action: str, item: dict, detail: str = "", simulated: bool = False,
            extra: dict | None = None) -> dict:
    row = {
        "platform": platform, "action": action, "simulated": simulated,
        "item_id": item.get("id"), "title": (item.get("title") or "")[:60],
        "url": item.get("url", ""), "score": item.get("score", 0),
        "detail": detail[:200], "at": time.time(),
    }
    if extra:
        row.update(extra)
    return db.col("platform_actions").insert(row, prefix="act_")


def _share_targets(platform: str) -> list[str]:
    s = share_cfg(platform)
    target = str(s.get("target", "douyin_private"))
    mapping = {
        "douyin_private": ["douyin_private"],
        "qq": ["qq"],
        "wechat": ["wechat"],
        "both": ["douyin_private", "qq"],
        "all": ["douyin_private", "qq", "wechat"],
    }
    return mapping.get(target, ["douyin_private"])


def _share(platform: str, item: dict) -> dict:
    s = share_cfg(platform)
    text = f"{item.get('title', '')} {item.get('url', '')}".strip()
    results = []
    for target in _share_targets(platform):
        try:
            if target == "douyin_private":
                rec = str(s.get("recipients", "owner"))
                ids: list[str] = []
                if rec in ("owner", "both") and str(s.get("owner_id") or "").strip():
                    ids.append(str(s["owner_id"]).strip())
                if rec in ("friends", "both"):
                    ids += [x.strip() for x in str(s.get("friend_ids", "")).split(",") if x.strip()]
                if not ids:
                    ids = ["owner"]
                for uid in ids:
                    res = douyin.send_private(uid, text)
                    results.append({"target": f"douyin:{uid}", "ok": True,
                                    "simulated": bool(res.get("simulated"))})
                continue
            elif target == "qq":
                qq = str(s.get("qq_number") or "").strip()
                if not qq:
                    results.append({"target": "qq", "ok": False, "msg": "未配置 QQ 号"})
                    continue
                res = onebot_v11.send_private(qq, text)
            elif target == "wechat":
                wxid = str(s.get("wxid") or "").strip()
                if not wxid:
                    results.append({"target": "wechat", "ok": False, "msg": "未配置 wxid"})
                    continue
                res = qq_wechat.send_text(wxid, text)
            else:
                continue
            ok = bool(res.get("ok", True))
            results.append({"target": target, "ok": ok, "simulated": bool(res.get("simulated")),
                            "msg": "" if ok else str(res.get("error") or res.get("wording") or "发送失败")[:120]})
        except Exception as exc:
            results.append({"target": target, "ok": False, "msg": str(exc)[:120]})
    ok_any = any(r.get("ok") for r in results)
    video_result = {"ok": False, "skipped": True}
    if s.get("send_video") and platform == "bilibili":
        video_result = _share_video(platform, item, s)
    detail = "; ".join(f"{r['target']}:{'ok' if r['ok'] else r.get('msg', 'fail')}" for r in results)
    if not video_result.get("skipped"):
        detail += f" | 视频:{'ok' if video_result.get('ok') else video_result.get('error', '失败')}"
    _record(platform, "share", item, detail,
            simulated=all(r.get("simulated") for r in results) if results else False,
            extra={"results": results, "video": video_result})
    return {"ok": ok_any or video_result.get("ok", False), "results": results, "video": video_result}


def _share_video(platform: str, item: dict, s: dict) -> dict:
    """下载视频 → ffmpeg 转码 → 通过 QQ/微信发送文件（抖音私信无公开上传接口）。"""
    try:
        from global_base.utils import ffmpeg_tool, file_io
        cache = file_io.ROOT / "data" / "cache" / "share"
        file_io.ensure_dir(cache)
        if platform != "bilibili":
            return {"ok": False, "error": "抖音私信视频上传无公开接口"}
        from global_base.database.base_db import db as _db
        cookie = ((_db.get_kv("platform_auth") or {}).get("bilibili") or {}).get("cookie", "")
        raw = cache / f"{item['id']}.mp4"
        if not raw.exists():
            bilibili.download(item["id"], str(raw), cookie)
        tr = ffmpeg_tool.transcode_for_share(raw, cache / f"{item['id']}_share.mp4", max_height=720)
        if not tr.get("ok"):
            return {"ok": False, "error": f"转码失败：{tr.get('error')}"}
        sent = []
        if str(s.get("target")) in ("qq", "both", "all") and s.get("qq_number"):
            sent.append(onebot_v11.send_video(s["qq_number"], tr["path"]))
        if str(s.get("target")) in ("wechat", "all") and s.get("wxid"):
            sent.append(qq_wechat.send_video(s["wxid"], tr["path"]))
        if not sent:
            return {"ok": False, "error": "未配置 QQ/微信 视频接收方"}
        return {"ok": any(x.get("ok") for x in sent), "path": tr["path"],
                "size": tr.get("size"), "sent": sent}
    except Exception as exc:
        log.warning("视频分享失败", {"err": repr(exc)[:140]})
        return {"ok": False, "error": str(exc)[:160]}


def _fetch(platform: str, limit: int) -> list[dict]:
    if platform == "bilibili":
        from global_base.database.base_db import db as _db
        auth = (_db.get_kv("platform_auth") or {}).get("bilibili") or {}
        return bilibili.feed(auth.get("cookie", ""), limit=limit)
    return douyin.feed(limit=limit)


def run_session(platform: str, manual: bool = False, max_items: int | None = None) -> dict:
    """执行一轮浏览；返回本轮摘要。"""
    with _lock:
        if platform in _running:
            return {"ok": False, "error": "本轮已在执行"}
        _running.add(platform)
    started = time.time()
    c = browse_cfg(platform)
    st = _today_state(platform)
    remaining = max(0, int(c.get("daily_max", 30)) - int(st.get("count", 0)))
    count = min(int(max_items or c.get("per_session", 6)), remaining)
    summary = {"platform": platform, "requested": count, "viewed": 0, "liked": 0, "commented": 0,
               "coined": 0, "shared": 0, "simulated": False, "items": []}
    if count <= 0:
        _running.discard(platform)
        return {"ok": False, "error": "今日已达上限", **summary}
    try:
        items = _fetch(platform, count)
        summary["simulated"] = bool(items) and all(i.get("simulated") for i in items)
        for item in items[:count]:
            item["score"] = score(item)
            dwell = random.uniform(float(c.get("dwell_min", 8)), float(c.get("dwell_max", 25)))
            if not manual:
                time.sleep(dwell)
            row = _record(platform, "view", item, f"停留 {dwell:.0f}s", bool(item.get("simulated")))
            summary["viewed"] += 1
            summary["items"].append({"title": item.get("title"), "score": item["score"],
                                     "simulated": item.get("simulated", False)})
            _act_interval(c)

            if platform == "bilibili":
                auth = (db.get_kv("platform_auth") or {}).get("bilibili") or {}
                cookie = auth.get("cookie", "")
                if cookie and random.random() < float(c.get("like_prob", 0.45)):
                    try:
                        bilibili.like(cookie, item["aid"])
                        summary["liked"] += 1
                        _record(platform, "like", item, "", False)
                    except Exception as exc:
                        _record(platform, "like_failed", item, str(exc)[:120], False)
                if cookie and random.random() < float(c.get("coin_prob", 0.2)):
                    try:
                        bilibili.coin(cookie, item["aid"])
                        summary["coined"] += 1
                        _record(platform, "coin", item, "", False)
                    except Exception as exc:
                        _record(platform, "coin_failed", item, str(exc)[:120], False)
                if cookie and random.random() < float(c.get("comment_prob", 0.15)):
                    text = random.choice(COMMENTS)
                    if random.random() < float(c.get("comment_at_prob", 0.05)):
                        text = "@主人 " + text
                    try:
                        bilibili.comment(cookie, item["aid"], text)
                        summary["commented"] += 1
                        _record(platform, "comment", item, text, False)
                    except Exception as exc:
                        _record(platform, "comment_failed", item, str(exc)[:120], False)
            else:
                if random.random() < float(c.get("like_prob", 0.45)):
                    try:
                        res = douyin.like(item["id"])
                        summary["liked"] += 1
                        _record(platform, "like", item, "", res.get("simulated", True))
                    except Exception as exc:
                        _record(platform, "like_failed", item, str(exc)[:120], True)
                if random.random() < float(c.get("comment_prob", 0.15)):
                    text = random.choice(COMMENTS)
                    if random.random() < float(c.get("comment_at_prob", 0.05)):
                        text = "@主人 " + text
                    try:
                        res = douyin.comment(item["id"], text)
                        summary["commented"] += 1
                        _record(platform, "comment", item, text, res.get("simulated", True))
                    except Exception as exc:
                        _record(platform, "comment_failed", item, str(exc)[:120], True)

            if item["score"] >= share_threshold(str(c.get("aggressiveness", "适中"))):
                res = _share(platform, item)
                if res.get("ok"):
                    summary["shared"] += 1

            st["count"] = int(st.get("count", 0)) + 1
            st["last_action"] = time.time()
            all_state = state()
            all_state[platform] = st
            _save_state(all_state)

        st["last_session"] = time.time()
        st["sessions"] = int(st.get("sessions", 0)) + 1
        all_state = state()
        all_state[platform] = st
        _save_state(all_state)
        bus.publish(EV_EXTERNAL, {"platform": platform, "summary": summary}, source="browse_engine")
        log.info("浏览完成", {"platform": platform, "viewed": summary["viewed"],
                             "liked": summary["liked"], "shared": summary["shared"]})
        return {"ok": True, "duration": round(time.time() - started, 1), **summary}
    except Exception as exc:
        log.warning("浏览失败", {"platform": platform, "err": repr(exc)[:150]})
        return {"ok": False, "error": str(exc)[:200], **summary}
    finally:
        with _lock:
            _running.discard(platform)


def _act_interval(c: dict) -> None:
    lo = float(c.get("action_interval_min", 40))
    hi = float(c.get("action_interval_max", 120))
    if hi > lo:
        time.sleep(min(3.0, random.uniform(lo, hi) / 40.0))  # 演示中压缩，真实节奏由平台限速


def run_async(platform: str, manual: bool = True) -> dict:
    if platform in _running:
        return {"ok": False, "error": "本轮正在执行"}
    t = threading.Thread(target=run_session, args=(platform, manual), daemon=True)
    t.start()
    return {"ok": True, "started": True}


def tick() -> None:
    """由生命心跳每分钟调用一次：满足条件就自动开始一轮。"""
    for platform in PLATFORMS:
        ok, reason = can_run(platform)
        if ok:
            run_async(platform, manual=False)
        elif reason not in ("未启用", "不在配置的时间段"):
            log.debug("暂不刷视频", {"platform": platform, "reason": reason})


def recent(limit: int = 40) -> list[dict]:
    rows = db.col("platform_actions").all()
    return rows[-limit:][::-1]


def summary(platform: str) -> dict:
    c = browse_cfg(platform)
    st = _today_state(platform)
    ok, reason = can_run(platform)
    return {
        "enabled": bool(config.get(f"platforms.{platform}.enabled")),
        "today_count": int(st.get("count", 0)),
        "daily_max": int(c.get("daily_max", 30)),
        "sessions": int(st.get("sessions", 0)),
        "last_action": st.get("last_action", 0),
        "can_run": ok,
        "reason": reason,
        "in_window": in_window(time.localtime(), c.get("windows") or []),
        "running": platform in _running,
        "aggressiveness": c.get("aggressiveness"),
        "share_target": share_cfg(platform).get("target"),
    }
