"""库存：把用户确认后的识别结果结构化保存，并让它一直保持最新。

  入库：识别确认后入库；生鲜订单到货自动入库（见 order.py）
  出库：单件“用完了 / 扔掉了”；“做了这道菜”一次扣掉这道菜用到的食材
  报告：每周浪费报告（扔掉几样、浪费多少钱、和上周比）
"""
from datetime import date, timedelta

from fastapi import APIRouter, HTTPException

from app import db
from app.schemas import (CookRequest, CookResponse, InventoryItem, InventoryResponse, InventorySaveRequest,
                         StatusRequest, WeeklyReport)
from app.services import catalog, fridge, grocery, recipes, shelf

router = APIRouter(prefix="/inventory", tags=["C4 库存"])


@router.post("")
def save(req: InventorySaveRequest):
    rows = []
    for it in req.items:
        cat = it.category or catalog.category_of(it.name)
        if cat is None:
            raise HTTPException(422, f"食材目录里没有：{it.name}")
        rows.append({**it.model_dump(), "category": cat})
    ids = db.add_inventory(req.user_id, rows, req.source)
    return {"saved": len(ids), "ids": ids}


@router.get("/{user_id}", response_model=InventoryResponse)
def list_items(user_id: str, today: date | None = None, status: str = "in_stock"):
    today = today or date.today()
    out = []
    for r in db.list_inventory(user_id, None if status == "all" else status):
        pd_ = date.fromisoformat(r["purchase_date"])
        od = date.fromisoformat(r["opened_date"]) if r["opened_date"] else None
        p = shelf.predict(r["category"], r["storage"], bool(r["opened"]), pd_, today, od)
        out.append(InventoryItem(id=r["id"], name=r["name"], category=r["category"], storage=r["storage"],
                                 opened=bool(r["opened"]), purchase_date=pd_, status=r["status"], **p))
    out.sort(key=lambda x: x.remaining_days)
    return InventoryResponse(today=today, items=out)


@router.post("/cook", response_model=CookResponse)
def cook(req: CookRequest):
    """做了这道菜：每样用到的食材扣掉一件，同名有多件时先扣剩余天数最少的那件。"""
    recipe = next((r for r in recipes.recipes() if r["name"] == req.dish_name), None)
    if recipe is None:
        raise HTTPException(404, f"没有这道菜：{req.dish_name}")
    today = req.today or date.today()
    rows = [r for r in db.list_inventory(req.user_id) if r["name"] in recipe["ingredients"]]
    rows.sort(key=lambda r: shelf.predict(r["category"], r["storage"], bool(r["opened"]),
                                          date.fromisoformat(r["purchase_date"]), today,
                                          date.fromisoformat(r["opened_date"]) if r["opened_date"] else None)["remaining_days"])
    closed = db.cook_dish(req.user_id, recipe["ingredients"], today, [r["id"] for r in rows])
    used = [r["name"] for r in closed]
    return CookResponse(dish_name=req.dish_name, used=used,
                        not_in_stock=[n for n in recipe["ingredients"] if n not in used])


@router.get("/{user_id}/report", response_model=WeeklyReport)
def weekly_report(user_id: str, today: date | None = None):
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
    rem = fridge.remaining_days(fridge.resolve_items(user_id, None), today)
    return WeeklyReport(
        week_start=start, week_end=today, used=len(this_week) - len(thrown), discarded=len(thrown),
        discard_rate=round(len(thrown) / len(this_week), 3) if this_week else 0.0,
        wasted_krw=wasted, discarded_items=[r["name"] for r in thrown],
        last_week_discarded=len(thrown_last), last_week_wasted_krw=wasted_last, change_krw=wasted - wasted_last,
        in_stock_expiring=sorted((n for n, p in rem.items() if 0 <= p["remaining_days"] <= recipes.SOON_DAYS),
                                 key=lambda n: rem[n]["remaining_days"]),
    )


@router.post("/{item_id}/status")
def set_status(item_id: int, req: StatusRequest):
    row = db.close_inventory(req.user_id, item_id, req.status, req.when or date.today())
    if row is None:
        raise HTTPException(404, "没有这件在库食材")
    return row


@router.delete("/{user_id}")
def clear(user_id: str):
    """演示用：清空某个用户的库存。"""
    return {"deleted": db.clear_inventory(user_id)}
