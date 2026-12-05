"""库存：把用户确认后的识别结果结构化保存，并记录“已用完 / 已扔掉”。"""
from datetime import date

from fastapi import APIRouter, HTTPException

from app import db
from app.schemas import InventoryItem, InventoryResponse, InventorySaveRequest, StatusRequest
from app.services import catalog, shelf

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
