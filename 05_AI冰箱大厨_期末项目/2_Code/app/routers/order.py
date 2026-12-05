"""下单联动：缺的食材 → 草案（检查每周上限）→ 用户确认 → 模拟平台下单 → 30 分钟内可撤销 → 到货自动入库。"""
from datetime import date

from fastapi import APIRouter, HTTPException

from app import db
from app.schemas import Order, OrderCancelRequest, OrderConfirmRequest, OrderDeliverRequest, OrderDraftRequest
from app.services import fridge, grocery, recipes

router = APIRouter(prefix="/order", tags=["下单联动（模拟生鲜平台）"])


def missing_for_dish(user_id: str, dish_name: str, today: date) -> list[str]:
    recipe = next((r for r in recipes.recipes() if r["name"] == dish_name), None)
    if recipe is None:
        raise HTTPException(404, f"没有这道菜：{dish_name}")
    rem = fridge.remaining_days(fridge.resolve_items(user_id, None), today)
    have = {n for n, p in rem.items() if p["remaining_days"] >= 0}
    return [n for n in recipe["ingredients"] if n not in have]


@router.post("/draft", response_model=Order)
def draft(req: OrderDraftRequest):
    names = req.items or (missing_for_dish(req.user_id, req.dish_name, req.today or date.today()) if req.dish_name else [])
    try:
        return grocery.draft(req.user_id, names, req.dish_name)
    except grocery.OrderError as e:
        raise HTTPException(e.status, str(e))


@router.post("/{order_id}/confirm", response_model=Order)
def confirm(order_id: str, req: OrderConfirmRequest):
    try:
        return grocery.confirm(order_id, req.user_id, req.expected_total)
    except grocery.OrderError as e:
        raise HTTPException(e.status, str(e))


@router.post("/{order_id}/cancel", response_model=Order)
def cancel(order_id: str, req: OrderCancelRequest):
    try:
        return grocery.cancel(order_id, req.user_id)
    except grocery.OrderError as e:
        raise HTTPException(e.status, str(e))


@router.post("/{order_id}/deliver", response_model=Order)
def deliver(order_id: str, req: OrderDeliverRequest):
    """模拟生鲜平台的到货通知：订单食材自动加入库存。"""
    try:
        return grocery.deliver(order_id, req.user_id, req.today or date.today())
    except grocery.OrderError as e:
        raise HTTPException(e.status, str(e))


@router.get("/list/{user_id}", response_model=list[Order])
def history(user_id: str):
    return db.list_orders(user_id)
