"""模拟补货。"""

from datetime import date

from fastapi import APIRouter

from app import db
from app.schemas import (
    MealDraftRequest,
    Order,
    OrderCancelRequest,
    OrderConfirmRequest,
    OrderDeliverRequest,
    OrderDraftRequest,
    UserId,
)
from app.services import grocery

router = APIRouter(prefix="/order", tags=["下单联动（模拟生鲜平台）"])


@router.post("/draft", response_model=Order)
def draft(req: OrderDraftRequest):
    return grocery.draft(req.user_id, req.items, req.dish_name, today=req.today)


@router.post("/meal-draft", response_model=Order)
def meal_draft(req: MealDraftRequest):
    return grocery.draft(
        req.user_id,
        today=req.today,
        dish_names=req.dish_names,
        expected_items=req.expected_items,
        expected_total=req.expected_total,
    )


@router.post("/{order_id}/confirm", response_model=Order)
def confirm(order_id: str, req: OrderConfirmRequest):
    return grocery.confirm(order_id, req.user_id, req.expected_total)


@router.post("/{order_id}/cancel", response_model=Order)
def cancel(order_id: str, req: OrderCancelRequest):
    return grocery.cancel(order_id, req.user_id)


@router.post("/{order_id}/deliver", response_model=Order)
def deliver(order_id: str, req: OrderDeliverRequest):
    return grocery.deliver(order_id, req.user_id, req.today or date.today())


@router.get("/list/{user_id}", response_model=list[Order])
def history(user_id: UserId):
    orders = db.list_orders(user_id)
    balance = grocery.budget(user_id)
    for order in orders:
        if order["status"] in grocery.DRAFTS:
            status = "pending_confirm" if order["total"] <= balance["available"] else "over_budget"
            order.update(status=status, spent_before=balance["spent"], weekly_budget=balance["weekly_budget"])
    return orders


@router.get("/budget/{user_id}")
def budget(user_id: UserId):
    return grocery.budget(user_id)
