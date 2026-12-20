"""AI 绘画、合规校验、交互补齐。"""
from __future__ import annotations

import base64
import hashlib
import html as html_lib
import json
import math
import random
import time
import urllib.error
import urllib.request

from global_base.config import config
from global_base.database.base_db import db
from global_base.observability.logger_core import log
from global_base.utils import file_io

IMG_DIR = file_io.ROOT / "data" / "cache" / "images"
SIZE_BY_RATIO = {"1:1": "1024x1024", "4:3": "1792x1024", "3:2": "1792x1024",
                 "16:9": "1792x1024", "3:4": "1024x1792", "2:3": "1024x1792",
                 "9:16": "1024x1792"}

BAD_WORDS = ["暴力", "血腥", "色情", "裸露", "政治", "恐怖袭击"]


def compliance(prompt: str) -> dict:
    hits = [w for w in BAD_WORDS if w in (prompt or "")]
    return {"ok": not hits, "hits": hits}


def _local_art(prompt: str, size: str = "1024x1024") -> str:
    """无外部模型时，用程序化 SVG 生成一张抽象画，保证可展示。"""
    file_io.ensure_dir(IMG_DIR)
    seed = int(hashlib.md5(f"{prompt}{time.time()}".encode()).hexdigest()[:8], 16)
    rnd = random.Random(seed)
    w, h = (size or "1024x1024").split("x") if "x" in (size or "") else ("1024", "1024")
    palettes = [
        ["#ffd479", "#ff9ec7", "#8fb8ff", "#20263a"],
        ["#8fe3d0", "#b79bff", "#ffb07a", "#151a2a"],
        ["#ff8a5c", "#ffd479", "#6d7fa8", "#0f1420"],
    ]
    pal = rnd.choice(palettes)
    shapes = []
    for i in range(14):
        cx, cy = rnd.uniform(0, int(w)), rnd.uniform(0, int(h))
        r = rnd.uniform(int(w) * 0.05, int(w) * 0.32)
        c = rnd.choice(pal)
        op = rnd.uniform(0.08, 0.4)
        shapes.append(f'<circle cx="{cx:.0f}" cy="{cy:.0f}" r="{r:.0f}" fill="{c}" opacity="{op:.2f}"/>')
    for i in range(6):
        y = rnd.uniform(0, int(h))
        shapes.append(f'<path d="M0 {y:.0f} Q {int(w)//2} {y + rnd.uniform(-200,200):.0f} {w} {y:.0f}" '
                      f'stroke="{rnd.choice(pal)}" stroke-width="{rnd.uniform(1,6):.1f}" fill="none" opacity="0.25"/>')
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">'
           f'<defs><radialGradient id="g" cx="50%" cy="40%"><stop offset="0%" stop-color="{pal[3]}"/>'
           f'<stop offset="100%" stop-color="#070a12"/></radialGradient></defs>'
           f'<rect width="100%" height="100%" fill="url(#g)"/>' + "".join(shapes) +
           f'<text x="40" y="{int(h)-40}" fill="#e8eeff" opacity="0.5" font-size="20" font-family="sans-serif">'
           f'{html_lib.escape(prompt[:40])}</text></svg>')
    name = f"art_{seed}.svg"
    file_io.write_text(IMG_DIR / name, svg)
    return f"/cache/images/{name}"


def image_models() -> list[dict]:
    """模型页中已启用的图像模型（不向前端暴露密钥）。"""
    out = []
    for m in (config.get("models.image", []) or []):
        if not m.get("enabled", True):
            continue
        out.append({"id": m.get("id", ""), "name": m.get("name", "未命名图像模型"),
                    "model": m.get("model", ""), "base_url": m.get("base_url", "")})
    return out


def resolve_image_model() -> dict | None:
    """根据 creation.image_model_id 读取图像模型；兼容旧版内联 api_url/api_key 配置。"""
    cfg = config.get("creation", {}) or {}
    selected = cfg.get("image_model_id") or ""
    models = config.get("models.image", []) or []
    if selected:
        for m in models:
            if m.get("id") == selected:
                if not m.get("enabled", True):
                    return None
                return {"id": m.get("id"), "name": m.get("name", ""), "model": m.get("model", ""),
                        "api_url": m.get("base_url", ""), "api_key": m.get("api_key", ""),
                        "size": SIZE_BY_RATIO.get(cfg.get("ratio", "1:1"), cfg.get("size", "1024x1024")),
                        "steps": cfg.get("steps", 0), "count": cfg.get("count", 1)}
        return None
    # 旧配置兼容：模型页有模型但未选择时不自动猜测，避免误用
    return None


def is_ready() -> tuple[bool, str]:
    cfg = config.get("creation", {}) or {}
    if not cfg.get("enabled"):
        return False, "绘画功能总开关未开启"
    if cfg.get("allow_generate", True) is False:
        return False, "生成权限已关闭"
    resolved = resolve_image_model()
    if cfg.get("image_model_id"):
        if not resolved:
            return False, "所选图像模型不存在或已禁用"
        if not (resolved.get("api_url") and resolved.get("model")):
            return False, "所选图像模型的接口地址或模型名不完整"
        return True, ""
    # 兼容旧版内联配置（没有模型页模型时）
    if cfg.get("api_url") and cfg.get("model"):
        return True, ""
    return False, "请先在模型页添加图像模型并在此处选择"


def generate(prompt: str, style: str = "", source: str = "manual",
             caption: str = "", share: bool = False) -> dict:
    cfg = config.get("creation", {}) or {}
    ready, why = is_ready()
    if not ready:
        return {"ok": False, "error": why}
    prompt = (prompt or "").strip()
    if not prompt:
        return {"ok": False, "error": "请填写绘画内容"}
    check = compliance(prompt)
    if not check["ok"]:
        return {"ok": False, "error": f"提示词包含不允许的内容：{','.join(check['hits'])}"}
    resolved = resolve_image_model()
    if resolved:
        cfg = {**cfg, **{k: v for k, v in resolved.items() if k in
                         ("api_url", "api_key", "model", "size", "count", "name", "steps")}}
    full_prompt = f"{cfg.get('prompt_prefix', '')} {prompt} {style}".strip()
    if cfg.get("negative_prompt"):
        full_prompt += f"\n避免出现：{cfg['negative_prompt']}"
    item = db.col("artworks").insert({
        "prompt": full_prompt, "user_prompt": prompt,
        "style": style or cfg.get("style", "soft"),
        "model": cfg.get("model") or "local-canvas", "model_id": cfg.get("image_model_id", ""),
        "status": "running", "source": source, "caption": caption or f"画下了：{prompt[:48]}",
        "created_at": time.time(), "url": "", "share": bool(share),
    })
    url = ""
    fallback = ""
    if cfg.get("api_url") and cfg.get("model"):
        try:
            url = _remote_generate(cfg, full_prompt)
        except Exception as exc:
            fallback = str(exc)[:160]
            log.warning("图像模型失败，转本地兜底生成", {"err": repr(exc)[:160]})
    if not url:
        url = _local_art(full_prompt, cfg.get("size", "1024x1024"))
        if not fallback:
            fallback = "未配置可用的远程图像模型，使用本地 SVG 兜底"
    db.col("artworks").update(item["id"], {"url": url, "status": "done",
                                           "fallback": fallback, "finished_at": time.time()})
    art = db.col("artworks").get(item["id"])
    art["ok"] = True
    if fallback:
        art["notice"] = fallback
    return art


def _remote_generate(cfg: dict, prompt: str) -> str:
    base = cfg["api_url"].rstrip("/")
    if base.endswith("/images/generations"):
        url = base
    else:
        url = base + "/images/generations"
    payload = {"model": cfg.get("model") or "dall-e-3", "prompt": prompt,
               "n": int(cfg.get("count", 1) or 1), "size": cfg.get("size", "1024x1024")}
    try:
        if int(cfg.get("steps", 0) or 0) > 0:
            payload["steps"] = int(cfg.get("steps"))
    except Exception:
        pass
    headers = {"Content-Type": "application/json"}
    if cfg.get("api_key"):
        headers["Authorization"] = f"Bearer {cfg['api_key']}"
    def _post(body: dict) -> dict:
        req = urllib.request.Request(url, data=json.dumps(body).encode(),
                                     headers=headers, method="POST")
        with urllib.request.urlopen(req, timeout=90) as resp:
            return json.loads(resp.read().decode("utf-8", "replace"))

    try:
        data = _post(payload)
    except urllib.error.HTTPError as exc:
        # 一些兼容接口不支持 steps；仅在 400 时去掉后重试一次
        if exc.code == 400 and "steps" in payload:
            payload.pop("steps", None)
            data = _post(payload)
        else:
            raise
    first = (data.get("data") or [{}])[0]
    if first.get("url"):
        try:
            with urllib.request.urlopen(first["url"], timeout=90) as img_resp:
                content = img_resp.read()
                ctype = (img_resp.headers.get("Content-Type") or "").lower()
            ext = "jpg" if "jpeg" in ctype or "jpg" in ctype else "webp" if "webp" in ctype else "gif" if "gif" in ctype else "png"
            file_io.ensure_dir(IMG_DIR)
            name = f"art_{int(time.time())}_{random.randint(1000, 9999)}.{ext}"
            (IMG_DIR / name).write_bytes(content)
            return f"/cache/images/{name}"
        except Exception as exc:
            log.warning("远程图像下载失败，保留远程地址", {"err": repr(exc)[:120]})
            return first["url"]
    if first.get("b64_json"):
        file_io.ensure_dir(IMG_DIR)
        name = f"art_{int(time.time())}_{random.randint(1000, 9999)}.png"
        (IMG_DIR / name).write_bytes(base64.b64decode(first["b64_json"]))
        return f"/cache/images/{name}"
    raise RuntimeError("图像接口未返回结果")


def artworks(limit: int = 100) -> list[dict]:
    return db.col("artworks").all()[-limit:][::-1]


def delete(item_id: str) -> bool:
    return db.col("artworks").delete(item_id)


def config_state() -> dict:
    return config.get("creation", {}) or {}


def save_config(patch: dict) -> dict:
    data = config.data.setdefault("creation", {})
    data.update({k: v for k, v in (patch or {}).items() if k in data})
    config.save()
    return config_state()
