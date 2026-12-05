"""下单联动：缺的食材 → 模拟生鲜平台下单。

安全步骤（老师要求的三道关）：
  1. 消费上限：本周已确认订单 + 这一单 > 每周上限 → 草案状态 over_budget，不能确认
  2. 下单前确认：草案只是 pending_confirm；用户在确认页看到金额，带着这个金额调用 confirm 才真正下单
  3. 撤销：确认后 30 分钟内（平台发货前）可以撤销，平台订单同步取消
到货：平台通知到货（模拟 webhook）→ 订单里的食材自动加入库存，库存不用手动更新
所有动作写进 logs/orders.jsonl。平台是模拟的（MockGroceryAPI），换真平台只需替换这个类。
"""
import csv
import json
import uuid
from datetime import date, datetime, timedelta
from functools import lru_cache
from pathlib import Path

from app import db
from app.services import catalog

ROOT = Path(__file__).resolve().parents[2]
LOG_PATH = ROOT / "logs" / "orders.jsonl"
CANCEL_WINDOW = timedelta(minutes=30)
REFERRAL_RATE = 0.05  # 收入模式：生鲜平台按推荐成交额给我们 5% 分成


@lru_cache
def price_list() -> dict[str, dict]:
    with (ROOT / "data" / "grocery_prices_MOCK.csv").open(encoding="utf-8") as f:
        return {r["name"]: {"unit": r["unit"], "price": int(r["price_krw"])} for r in csv.DictReader(f)}


class MockGroceryAPI:
    """模拟生鲜平台 API：下单返回平台订单号，取消返回是否成功。"""
    orders: dict[str, str] = {}

    @classmethod
    def place(cls, lines: list[dict]) -> str:
        pid = "MOCK-" + uuid.uuid4().hex[:8].upper()
        cls.orders[pid] = "placed"
        return pid

    @classmethod
    def cancel(cls, pid: str) -> bool:
        if cls.orders.get(pid, "placed") != "placed":
            return False
        cls.orders[pid] = "cancelled"
        return True


class OrderError(Exception):
    def __init__(self, status: int, msg: str):
        super().__init__(msg)
        self.status = status


def _now() -> datetime:
    return datetime.now().replace(microsecond=0)


def _log(event: str, order: dict) -> None:
    LOG_PATH.parent.mkdir(exist_ok=True)
    with LOG_PATH.open("a", encoding="utf-8") as f:
        f.write(json.dumps({"ts": _now().isoformat(), "event": event, "order_id": order["id"],
                            "status": order["status"], "total": order["total"]}, ensure_ascii=False) + "\n")


def draft(user_id: str, names: list[str], dish_name: str | None = None) -> dict:
    prices = price_list()
    unknown = [n for n in names if n not in prices]
    if unknown:
        raise OrderError(422, f"平台上没有：{'、'.join(unknown)}")
    if not names:
        raise OrderError(400, "没有要买的食材")
    lines = [{"name": n, "unit": prices[n]["unit"], "unit_price": prices[n]["price"], "qty": 1,
              "subtotal": prices[n]["price"]} for n in dict.fromkeys(names)]
    total = sum(l["subtotal"] for l in lines)
    budget = db.load_profile(user_id)["weekly_budget"]
    spent = db.spent_since(user_id, (_now() - timedelta(days=7)).isoformat())
    order = {"id": uuid.uuid4().hex[:10], "user_id": user_id, "dish_name": dish_name, "items": lines,
             "total": total, "weekly_budget": budget, "spent_before": spent,
             "status": "pending_confirm" if spent + total <= budget else "over_budget",
             "platform_order_id": None, "referral_fee": 0, "created_at": _now().isoformat(),
             "confirmed_at": None, "cancel_deadline": None, "cancelled_at": None, "delivered_at": None}
    db.save_order(order)
    _log("draft", order)
    return order


def confirm(order_id: str, user_id: str, expected_total: int) -> dict:
    order = _get(order_id, user_id)
    if order["status"] == "over_budget":
        raise OrderError(409, f"超出每周上限：本周已花 {order['spent_before']}，这一单 {order['total']}，上限 {order['weekly_budget']}")
    if order["status"] != "pending_confirm":
        raise OrderError(409, f"订单状态是 {order['status']}，不能确认")
    if expected_total != order["total"]:
        raise OrderError(409, "确认金额和订单金额不一致，请刷新后重新确认")
    spent = db.spent_since(user_id, (_now() - timedelta(days=7)).isoformat())  # 确认时再查一次上限
    if spent + order["total"] > order["weekly_budget"]:
        order["status"] = "over_budget"
        db.save_order(order)
        raise OrderError(409, "确认时发现已超出每周上限")
    now = _now()
    order.update(status="confirmed", platform_order_id=MockGroceryAPI.place(order["items"]),
                 referral_fee=round(order["total"] * REFERRAL_RATE), confirmed_at=now.isoformat(),
                 cancel_deadline=(now + CANCEL_WINDOW).isoformat())
    db.save_order(order)
    _log("confirm", order)
    return order


def cancel(order_id: str, user_id: str) -> dict:
    order = _get(order_id, user_id)
    if order["status"] in ("pending_confirm", "over_budget"):
        order.update(status="cancelled", cancelled_at=_now().isoformat())  # 草案直接作废
    elif order["status"] == "confirmed":
        if _now() > datetime.fromisoformat(order["cancel_deadline"]):
            raise OrderError(409, "已超过撤销时限（平台已发货）")
        if not MockGroceryAPI.cancel(order["platform_order_id"]):
            raise OrderError(502, "平台取消失败")
        order.update(status="cancelled", cancelled_at=_now().isoformat(), referral_fee=0)
    elif order["status"] == "delivered":
        raise OrderError(409, "已经到货，不能撤销")
    else:
        raise OrderError(409, "订单已撤销")
    db.save_order(order)
    _log("cancel", order)
    return order


def deliver(order_id: str, user_id: str, today: date) -> dict:
    """平台到货通知（模拟 webhook）：订单里的食材以到货日为购买日加入库存。"""
    order = _get(order_id, user_id)
    if order["status"] != "confirmed":
        raise OrderError(409, f"订单状态是 {order['status']}，只有已下单的订单才能到货")
    db.add_inventory(user_id, [{"name": l["name"], "category": _category(l["name"]), "storage": "fridge",
                                "opened": False, "purchase_date": today} for l in order["items"]], "order")
    order.update(status="delivered", delivered_at=_now().isoformat())
    db.save_order(order)
    _log("deliver", order)
    return order


def _category(name: str) -> str:
    return catalog.category_of(name) or "vegetable"


def _get(order_id: str, user_id: str) -> dict:
    order = db.load_order(order_id)
    if order is None or order["user_id"] != user_id:
        raise OrderError(404, "没有这个订单")
    return order
