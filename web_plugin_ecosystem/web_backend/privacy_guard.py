"""隐私数据隔离、密钥掩码、权限管控。"""
from __future__ import annotations

MASK = "••••••"
SECRET_HINTS = ("api_key", "token", "secret", "password", "password_hash", "key")


def _is_secret(key: str) -> bool:
    k = key.lower()
    if k in ("key", "keys"):
        return True
    return any(h in k for h in SECRET_HINTS)


def mask(data, parent: str = ""):
    if isinstance(data, dict):
        out = {}
        for k, v in data.items():
            if isinstance(v, (dict, list)):
                out[k] = mask(v, k)
            elif _is_secret(k) and isinstance(v, str) and v:
                out[k] = MASK
                out[f"{k}_masked"] = True
            else:
                out[k] = v
        return out
    if isinstance(data, list):
        return [mask(i, parent) for i in data]
    return data


def strip_masked(patch):
    """提交上来的掩码值不覆盖真实密钥。"""
    if isinstance(patch, dict):
        out = {}
        for k, v in patch.items():
            if k.endswith("_masked"):
                continue
            if v == MASK:
                continue
            out[k] = strip_masked(v)
        return out
    if isinstance(patch, list):
        return [strip_masked(i) for i in patch]
    return patch


def redact_text(text: str) -> str:
    import re
    text = re.sub(r"(sk-[A-Za-z0-9]{6})[A-Za-z0-9]+", r"\1•••", text)
    text = re.sub(r"(\d{4})\d{6,}(\d{4})", r"\1••••\2", text)
    return text
