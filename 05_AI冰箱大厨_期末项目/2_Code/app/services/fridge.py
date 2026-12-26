"""按批次计算，不把同名的旧批次与新批次混在一起。推荐、代理、补货和做菜使用相同的结果。"""

from datetime import date

from app import db
from app.services import catalog, recipes, shelf


def resolve_items(user_id: str, items: list[dict] | None = None) -> list[dict]:
    if items is not None:
        return [{**it, "category": catalog.category_of(it["name"])} for it in items]
    return db.list_inventory(user_id)


def _date(value) -> date | None:
    return date.fromisoformat(value) if isinstance(value, str) else value


def check_dates(item: dict, today: date) -> None:
    if _date(item["purchase_date"]) > today or (_date(item.get("opened_date")) or today) > today:
        raise ValueError(f"{item['name']}的购买日或开封日晚于当前日期，请核对。")


def assess(item: dict, today: date, allergens: set[str]) -> dict:
    bought, opened, use_by = (_date(item.get(k)) for k in ("purchase_date", "opened_date", "use_by"))
    name, cat = item["name"], item["category"]
    storage = item.get("storage", "fridge")
    is_open = bool(item.get("opened"))
    hit = bool(catalog.conflicts([name], allergens))
    reason = None
    if bought > today or (opened and opened > today):
        reason = "购买或开封日期晚于当前日期"
    elif catalog.category_of(name) != cat or not shelf.supported(cat, storage, is_open):
        reason = "请核对食材和存放方式"
    p = shelf.predict(cat, storage, is_open, bought, today, opened, use_by, name)
    if not reason and p["remaining_days"] < 0:
        reason = "已过包装截止日" if use_by and use_by < today else "已超过估算期限"
    if not reason and hit:
        reason = "含已登记的过敏原"
    if not reason and allergens.difference(catalog.allergen_tags()):
        reason = "档案有未支持的过敏原，请核对"
    return {**item, **p, "allergen_hit": hit, "hold_reason": reason}


class Snapshot:
    def __init__(self, items: list[dict], today: date, allergens: set[str]):
        self.allergens = allergens
        self.rows = sorted(
            (assess(i, today, allergens) for i in items),
            key=lambda x: (x["remaining_days"], x["name"], x.get("id", 0)),
        )
        self.first: dict[str, dict] = {}
        for row in self.rows:
            if not row["hold_reason"]:
                self.first.setdefault(row["name"], row)
        self.usable = {name: r["remaining_days"] for name, r in self.first.items()}
        self.expired = sorted({r["name"] for r in self.rows if r["remaining_days"] < 0})
        self.withheld = sorted(
            {r["name"] for r in self.rows if r["hold_reason"] and r["remaining_days"] >= 0}
        )
        self.soon = [n for n, d in self.usable.items() if d <= recipes.SOON_DAYS]

    def batch_ids(self, names) -> list[int]:
        return [self.first[n]["id"] for n in names if n in self.first and "id" in self.first[n]]

    def missing(self, recipe: dict) -> list[str]:
        return [name for name in recipe["ingredients"] if name not in self.first]


def snapshot(user_id: str, today: date, items: list[dict] | None = None) -> Snapshot:
    rows = resolve_items(user_id, items)
    if items is not None:
        for item in rows:
            check_dates(item, today)
    return Snapshot(rows, today, set(db.load_allergens(user_id)))
