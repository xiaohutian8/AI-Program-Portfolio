"""唯一的外部模型入口。只向 DeepSeek 官方地址发送请求，不把密钥或上游报错传回前端。"""

import json
import os

import httpx

from app import cost

ENDPOINT = "https://api.deepseek.com/chat/completions"
FLASH = "deepseek-flash"
MODELS = (FLASH, "deepseek-v4-pro")


def text_model() -> str:
    name = os.getenv("DEEPSEEK_MODEL", "").strip()
    return name if name in MODELS else FLASH


def available() -> bool:
    return bool(os.getenv("DEEPSEEK_API_KEY", "").strip())


def chat(system: str, user: str | list, json_mode: bool = False, max_tokens: int = 400) -> str | None:
    key = os.getenv("DEEPSEEK_API_KEY", "").strip()
    if not key or cost.failed():
        return None
    model = FLASH if isinstance(user, list) else text_model()
    data = {
        "model": model,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        "temperature": 0,
        "max_tokens": max_tokens,
        "thinking": {"type": "disabled"},
    }
    if json_mode:
        data["response_format"] = {"type": "json_object"}
    cost.attempt()
    try:
        response = httpx.post(
            ENDPOINT,
            json=data,
            headers={"Authorization": f"Bearer {key}"},
            timeout=httpx.Timeout(25.0, connect=5.0),
            follow_redirects=False,
        )
        response.raise_for_status()
        payload = response.json()
        usage = payload.get("usage") or {}
        cost.add_tokens(
            usage.get("prompt_tokens"),
            usage.get("completion_tokens"),
            usage.get("prompt_cache_hit_tokens", 0),
            model != text_model(),
        )
        choice = payload["choices"][0]
        content = choice["message"]["content"]
        if choice.get("finish_reason", "stop") == "stop" and isinstance(content, str) and content.strip():
            return content.strip()
    except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError, AttributeError, RecursionError):
        pass
    cost.fail()
    return None


def chat_json(system: str, user: str | list, max_tokens: int = 400) -> dict | None:
    out = chat(system, user, json_mode=True, max_tokens=max_tokens)
    if out:
        try:
            value = json.loads(out)
            if isinstance(value, dict):
                return value
        except (ValueError, RecursionError):
            pass
        cost.fail()
    return None
