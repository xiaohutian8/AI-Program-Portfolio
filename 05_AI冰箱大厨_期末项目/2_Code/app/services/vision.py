"""C1 第一步：冰箱照片 → 食材清单（视觉 LLM 负责“看懂”）。

LLM 只输出名字和置信度；名字必须落在食材目录里，目录外的一律丢弃（防止幻觉食材）。
"""
import base64

from app.services import catalog, llm

REVIEW_THRESHOLD = 0.7


def recognize_photo(image_bytes: bytes, mime: str) -> list[dict] | None:
    names = "、".join(catalog.ingredients().keys())
    b64 = base64.b64encode(image_bytes).decode()
    data = llm.chat_json(
        "你识别冰箱照片里的食材。只能从给定的食材名单里选，看不清的给低置信度。"
        '输出 JSON：{"ingredients":[{"name":"食材名","confidence":0~1}]}',
        [
            {"type": "text", "text": f"食材名单：{names}"},
            {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64}"}},
        ],
        max_tokens=300,
    )
    if data is None:
        return None
    known = catalog.ingredients()
    out = []
    for it in data.get("ingredients", []):
        name = str(it.get("name", "")).strip()
        if name in known:
            out.append({"name": name, "confidence": max(0.0, min(1.0, float(it.get("confidence", 0))))})
    return out


def needs_review(items: list[dict], allergens_found: list[str]) -> bool:
    return bool(allergens_found) or any(i["confidence"] < REVIEW_THRESHOLD for i in items)
