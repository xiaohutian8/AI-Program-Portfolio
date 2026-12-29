"""模拟补货。草案、确认、撤销与到货各自原子执行，不向任何外部平台下单。"""

import csv
import json
import uuid
from collections.abc import Iterable
from datetime import date, datetime, timedelta
from functools import lru_cache
from pathlib import Path

from app import db
from app.services import catalog, fridge, recipes

ROOT = Path(__file__).resolve().parents[2]
LOG_PATH = ROOT / "logs" / "orders.jsonl"
CANCEL_WINDOW = timedelta(minutes=30)
REFERRAL_RATE = 0.05
DRAFTS = ("pending_confirm", "over_budget")


@lru_cache
def price_list() -> dict[str, dict]:
    with (ROOT / "data" / "grocery_prices_MOCK.csv").open(encoding="utf-8") as f:
        return {r["name"]: {"unit": r["unit"], "price": int(r["price_krw"])} for r in csv.DictReader(f)}


class MockGroceryAPI:
    """状态以本机订单表为准，重启后依然可以撤销。"""

    @staticmethod
    def place(lines: list[dict]) -> str:
        return "MOCK-" + uuid.uuid4().hex[:12].upper()

    @staticmethod
    def cancel(pid: str) -> bool:
        return bool(pid and pid.startswith("MOCK-"))


class OrderError(Exception):
    def __init__(self, status: int, msg: str):
        super().__init__(msg)
        self.status = status


def _now() -> datetime:
    return datetime.now().replace(microsecond=0)


def _log(event: str, order: dict) -> None:
    try:
        LOG_PATH.parent.mkdir(exist_ok=True, parents=True)
        with LOG_PATH.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"ts": _now().isoformat(), "event": event, "status": order["status"]}) + "\n")
    except OSError:
        pass


def budget(user_id: str) -> dict:
    cap = db.load_profile(user_id)["weekly_budget"]
    spent = db.spent_since(user_id, (_now() - timedelta(days=7)).isoformat())
    return {"weekly_budget": cap, "spent": spent, "available": max(0, cap - spent)}


def _ingredients_for(dish_names: list[str]) -> dict[str, list[str]]:
    """去重食材，保留每样食材对应的菜，便于核对份量。"""
    needed: dict[str, list[str]] = {}
    for name in dict.fromkeys(dish_names):
        recipe = recipes.find(name)
        if recipe is None:
            raise OrderError(404, "找不到这道菜。")
        for food in dict.fromkeys(recipe["ingredients"]):
            needed.setdefault(food, []).append(name)
    return needed


def _check_food(required: set[str], tags: set[str]) -> None:
    if tags.difference(catalog.allergen_tags()):
        raise OrderError(409, "档案中有暂不支持的过敏原，请先核对。")
    hit = catalog.conflicts(required, tags)
    if hit:
        raise OrderError(409, "已拦截与过敏档案冲突的采购，涉及" + "、".join(hit) + "。")


def estimate(names: Iterable[str]) -> int:
    """按目录中的模拟单价，每种主料计一份。"""
    prices = price_list()
    return sum(prices[name]["price"] for name in dict.fromkeys(names))


def meal_plan(user_id: str, dish_names: list[str], today: date) -> dict:
    """只读预览。目录没有每人份用量，每种缺料仅按一份模拟包装计价。"""
    selected = list(dict.fromkeys(dish_names))
    needed = _ingredients_for(selected)
    state = fridge.snapshot(user_id, today)
    _check_food(set(needed), state.allergens)
    prices = price_list()
    choices = []
    for recipe in recipes.recipes():
        if recipes.recipe_allergens(recipe) & state.allergens:
            continue
        choices.append(
            {
                "name": recipe["name"],
                "ingredients": recipe["ingredients"],
                "missing": state.missing(recipe),
                "soon": [name for name in state.soon if name in recipe["ingredients"]],
            }
        )
    choices.sort(key=lambda r: (-len(r["soon"]), len(r["missing"])))
    ingredients = [
        {
            "name": food,
            "dishes": dishes,
            "in_stock": food in state.usable,
            "soon": food in state.soon,
            "unit": prices[food]["unit"],
            "price": prices[food]["price"],
        }
        for food, dishes in needed.items()
    ]
    return {
        "choices": choices,
        "selected": selected,
        "excluded_count": len(recipes.recipes()) - len(choices),
        "ingredients": ingredients,
        "total": estimate(name for name in needed if name not in state.usable),
        "available": budget(user_id)["available"],
    }


def draft(
    user_id: str,
    names: list[str] | None = None,
    dish_name: str | None = None,
    *,
    today: date | None = None,
    run_id: str | None = None,
    dish_names: list[str] | None = None,
    source_items: list[dict] | None = None,
    expected_items: list[str] | None = None,
    expected_total: int | None = None,
) -> dict:
    prices = price_list()
    with db.transaction():
        if dish_names is not None:
            if not dish_names or names is not None or dish_name is not None:
                raise OrderError(422, "请单独提供要搭配的菜名。")
            dish_names = list(dict.fromkeys(dish_names))
        needed = _ingredients_for(dish_names or ([dish_name] if dish_name else []))
        if names is not None:
            names = list(dict.fromkeys(catalog.normalize(n) for n in names))
        _check_food(set(needed) | set(names or []), set(db.load_allergens(user_id)))
        # 临时清单和真实库存分开判断。仅按在库批次生成的草案能在确认时重新核对库存。
        from_stock = names is None and bool(needed) and source_items is None
        if names is None and needed:
            state = fridge.snapshot(user_id, today or date.today(), source_items)
            names = [name for name in needed if name not in state.usable]
        if not names:
            raise OrderError(409, "食材已齐，无需补货。")
        if any(n not in prices or not catalog.category_of(n) for n in names):
            raise OrderError(422, "采购清单含有目录外的食材。")
        lines = [
            {
                "name": n,
                "unit": prices[n]["unit"],
                "unit_price": prices[n]["price"],
                "qty": 1,
                "subtotal": prices[n]["price"],
            }
            for n in names
        ]
        total = estimate(names)
        if dish_names and (total != expected_total or sorted(expected_items or []) != sorted(names)):
            raise OrderError(409, "库存或价格已变化，请重新查看合并清单。")
        balance = budget(user_id)
        order = {
            "id": uuid.uuid4().hex,
            "user_id": user_id,
            "dish_name": dish_name,
            "dish_names": dish_names,
            "items": lines,
            "total": total,
            "weekly_budget": balance["weekly_budget"],
            "spent_before": balance["spent"],
            "status": "pending_confirm" if total <= balance["available"] else "over_budget",
            "platform_order_id": None,
            "referral_fee": 0,
            "created_at": _now().isoformat(),
            "confirmed_at": None,
            "cancel_deadline": None,
            "cancelled_at": None,
            "delivered_at": None,
            "agent_run_id": run_id,
            "stock_date": (today or date.today()).isoformat() if from_stock else None,
        }
        db.save_order(order)
    _log("draft", order)
    return order


def _get(order_id: str, user_id: str) -> dict:
    order = db.load_order(order_id)
    if order is None or order["user_id"] != user_id:
        raise OrderError(404, "没有这个订单。")
    return order


def confirm(order_id: str, user_id: str, expected_total: int) -> dict:
    with db.transaction():
        order = _get(order_id, user_id)
        if order["status"] not in DRAFTS:
            raise OrderError(409, "这张草案已经处理，请刷新订单。")
        names = [line["name"] for line in order["items"]]
        picked = order.get("dish_names") or ([order["dish_name"]] if order["dish_name"] else [])
        needed = _ingredients_for(picked)
        _check_food(set(names) | set(needed), set(db.load_allergens(user_id)))
        current = sum(price_list().get(n, {}).get("price", 0) for n in names)
        if not current or current != expected_total or expected_total != order["total"]:
            raise OrderError(409, "确认金额与当前价格不一致，请重新生成草案。")
        if order["stock_date"]:
            stock_day = date.fromisoformat(order["stock_date"])
            if stock_day == datetime.fromisoformat(order["created_at"]).date():
                stock_day = date.today()
            state = fridge.snapshot(user_id, stock_day)
            if set(needed).difference(state.usable) != set(names):
                raise OrderError(409, "库存已变化，请作废旧草案并重新推荐。")
        balance = budget(user_id)
        if current > balance["available"]:
            raise OrderError(409, f"近 7 天还可用 ₩{balance['available']:,}，这笔采购已超出上限。")
        now = _now()
        order.update(
            status="confirmed",
            weekly_budget=balance["weekly_budget"],
            spent_before=balance["spent"],
            platform_order_id=MockGroceryAPI.place(order["items"]),
            referral_fee=round(current * REFERRAL_RATE),
            confirmed_at=now.isoformat(),
            cancel_deadline=(now + CANCEL_WINDOW).isoformat(),
        )
        db.save_order(order)
    _log("confirm", order)
    return order


def cancel(order_id: str, user_id: str, *, draft_only: bool = False) -> dict:
    with db.transaction():
        order = _get(order_id, user_id)
        if order["status"] == "confirmed" and not draft_only:
            if _now() > datetime.fromisoformat(order["cancel_deadline"]):
                raise OrderError(409, "已超过 30 分钟撤销时限。")
            if not MockGroceryAPI.cancel(order["platform_order_id"]):
                raise OrderError(502, "模拟平台撤销失败。")
        elif order["status"] not in DRAFTS:
            raise OrderError(409, "订单状态已变化，不能执行这次操作。")
        order.update(status="cancelled", cancelled_at=_now().isoformat(), referral_fee=0)
        db.save_order(order)
    _log("cancel", order)
    return order


def deliver(order_id: str, user_id: str, today: date) -> dict:
    with db.transaction():
        order = _get(order_id, user_id)
        if order["status"] != "confirmed":
            raise OrderError(409, "只有已确认且未到货的订单可以入库。")
        items = [
            {
                "name": line["name"],
                "category": catalog.category_of(line["name"]),
                "storage": "fridge",
                "opened": False,
                "purchase_date": today,
            }
            for line in order["items"]
        ]
        db.add_inventory(user_id, items, "order")
        order.update(status="delivered", delivered_at=_now().isoformat())
        db.save_order(order)
    _log("deliver", order)
    return order
