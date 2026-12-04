"""LLM 调用的唯一入口：只负责“理解、选择、解释”，不让它算数字（评分 B2）。

没有 OPENAI_API_KEY 时返回 None，调用方必须有不用 LLM 的退路，这样组员不配 Key 也能跑通。
"""
import json
import os

from app import cost

CHAT_MODEL = os.getenv("CHAT_MODEL", "gpt-4o-mini")


def available() -> bool:
    return bool(os.getenv("OPENAI_API_KEY"))


def _client():
    from openai import OpenAI
    return OpenAI()


def chat(system: str, user, json_mode: bool = False, max_tokens: int = 400) -> str | None:
    """user 可以是字符串，也可以是 OpenAI 的多模态 content 列表（图片识别时用）。"""
    if not available():
        return None
    kwargs = {"response_format": {"type": "json_object"}} if json_mode else {}
    resp = _client().chat.completions.create(
        model=CHAT_MODEL,
        messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
        temperature=0.2,
        max_tokens=max_tokens,
        **kwargs,
    )
    u = resp.usage
    cost.add_tokens(CHAT_MODEL, u.prompt_tokens, u.completion_tokens)
    return resp.choices[0].message.content


def chat_json(system: str, user, max_tokens: int = 400) -> dict | None:
    out = chat(system, user, json_mode=True, max_tokens=max_tokens)
    if out is None:
        return None
    try:
        return json.loads(out)
    except json.JSONDecodeError:
        return None
