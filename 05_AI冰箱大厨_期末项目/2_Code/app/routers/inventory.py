"""库存：把用户确认后的识别结果结构化保存，并让它一直保持最新。

入库：识别确认后入库；生鲜订单到货自动入库（见 order.py）
出库：单件“用完了 / 扔掉了”；“做了这道菜”一次扣掉这道菜用到的食材
报告：每周浪费报告（扔掉几样、浪费多少钱、和上周比）
"""

from datetime import date, timedelta
from typing import Literal

from fastapi import APIRouter, HTTPException

from app import db
from app.schemas import (
    CookRequest,
    CookResponse,
    InventoryItem,
    InventoryResponse,
    InventorySaveRequest,
    OpenRequest,
    StatusRequest,
    UserId,
    WeeklyReport,
)
from app.services import catalog, fridge, grocery, recipes

router = APIRouter(prefix="/inventory", tags=["C4 库存"])


@router.post("")
def save(req: InventorySaveRequest):
    rows = [it.model_dump() for it in req.items]
    try:
        for row in rows:
            fridge.check_dates(row, req.today or date.today())
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    ids = db.add_inventory(req.user_id, rows, req.source)
    return {"saved": len(ids), "ids": ids}


@router.get("/{user_id}", response_model=InventoryResponse)
def list_items(
    user_id: UserId,
    today: date | None = None,
    status: Literal["in_stock", "used", "discarded", "all"] = "in_stock",
):
    today = today or date.today()
    rows = db.list_inventory(user_id, None if status == "all" else status)
    state = fridge.Snapshot(rows, today, set(db.load_allergens(user_id)))
    return InventoryResponse(today=today, items=[InventoryItem(**r) for r in state.rows])


@router.post("/{item_id}/open")
def mark_opened(item_id: int, req: OpenRequest):
    if req.opened_date > (req.today or date.today()):
        raise HTTPException(422, "开封日期不能晚于当前日期。")
    try:
        if not db.open_inventory(req.user_id, item_id, req.opened_date):
            raise HTTPException(409, "这批食材已开封或已不在库，请刷新。")
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    return {"id": item_id, "opened_date": req.opened_date}


@router.post("/cook", response_model=CookResponse)
def cook(req: CookRequest):
    """核对整道菜的可用批次。缺料、档案变化或页面已过时均不扣库存。"""
    recipe = recipes.find(req.dish_name)
    if recipe is None:
        raise HTTPException(404, f"没有这道菜：{req.dish_name}")
    today = req.today or date.today()
    with db.transaction():
        state = fridge.snapshot(req.user_id, today)
        if catalog.conflicts(recipe["ingredients"], state.allergens):
            raise HTTPException(409, "这道菜与已登记的过敏原冲突，未扣库存。")
        missing = state.missing(recipe)
        if missing:
            raise HTTPException(409, "缺少可用的" + "、".join(missing) + "，未扣库存。")
        ids = state.batch_ids(recipe["ingredients"])
        if req.batch_ids is not None and sorted(req.batch_ids) != sorted(ids):
            raise HTTPException(409, "食材批次已发生变化，请重新推荐。")
        for item_id in ids:
            if db.close_inventory(req.user_id, item_id, "used", today) is None:
                raise HTTPException(409, "库存有变化，请刷新后重试。")
    return CookResponse(dish_name=req.dish_name, used=recipe["ingredients"], not_in_stock=[])


@router.get("/{user_id}/report", response_model=WeeklyReport)
def weekly_report(user_id: UserId, today: date | None = None):
    """每周浪费报告：最近 7 天（含今天）vs 再往前 7 天。浪费金额按生鲜平台价格表估算。"""
    today = today or date.today()
    end = today + timedelta(days=1)
    start, prev = end - timedelta(days=7), end - timedelta(days=14)
    price = {n: v["price"] for n, v in grocery.price_list().items()}
    this_week = db.closed_between(user_id, start, end)
    last_week = db.closed_between(user_id, prev, start)
    thrown = [r for r in this_week if r["status"] == "discarded"]
    thrown_last = [r for r in last_week if r["status"] == "discarded"]
    wasted = sum(price.get(r["name"], 0) for r in thrown)
    wasted_last = sum(price.get(r["name"], 0) for r in thrown_last)
    state = fridge.snapshot(user_id, today)
    return WeeklyReport(
        week_start=start,
        week_end=today,
        used=len(this_week) - len(thrown),
        discarded=len(thrown),
        discard_rate=round(len(thrown) / len(this_week), 3) if this_week else 0.0,
        wasted_krw=wasted,
        discarded_items=[r["name"] for r in thrown],
        last_week_discarded=len(thrown_last),
        last_week_wasted_krw=wasted_last,
        change_krw=wasted - wasted_last,
        in_stock_expiring=state.soon,
    )


@router.post("/{item_id}/status")
def set_status(item_id: int, req: StatusRequest):
    try:
        row = db.close_inventory(req.user_id, item_id, req.status, req.when or date.today())
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    if row is None:
        raise HTTPException(404, "没有这件在库食材")
    return {"id": item_id, "status": row["status"], "closed_date": row["closed_date"]}


@router.delete("/{user_id}")
def clear(user_id: UserId):
    """演示用：清空某个用户的库存。"""
    return {"deleted": db.clear_inventory(user_id)}
