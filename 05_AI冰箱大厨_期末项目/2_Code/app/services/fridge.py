"""库存 → 剩余天数：推荐、下单、AI 代理共用的一步。"""
from datetime import date

from app import db
from app.services import catalog, shelf


def resolve_items(user_id: str, items: list[dict] | None) -> list[dict]:
    """请求里带了食材就用请求的；没带就读库存里“在库”的食材。"""
    if items:
        out = []
        for it in items:
            cat = it.get("category") or catalog.category_of(it["name"])
            if cat is None:
                raise ValueError(f"无法确定类别：{it['name']}")
            out.append({**it, "category": cat})
        return out
    return [{**r, "opened": bool(r["opened"]), "purchase_date": date.fromisoformat(r["purchase_date"]),
             "opened_date": date.fromisoformat(r["opened_date"]) if r["opened_date"] else None}
            for r in db.list_inventory(user_id)]


def remaining_days(items: list[dict], today: date) -> dict[str, dict]:
    """食材名 → 预测结果。同名食材有多件时，取剩余天数最少的那件（最该先用的）。"""
    out: dict[str, dict] = {}
    for it in items:
        p = shelf.predict(it["category"], it.get("storage", "fridge"), it.get("opened", False),
                          it["purchase_date"], today, it.get("opened_date"))
        if it["name"] not in out or p["remaining_days"] < out[it["name"]]["remaining_days"]:
            out[it["name"]] = p
    return out
