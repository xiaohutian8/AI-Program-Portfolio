"""C2 /predict：F2 预测每样食材还能放几天（代码 + 模型，不用 LLM）。"""
from datetime import date

from fastapi import APIRouter

from app.schemas import PredictRequest, PredictResponse, PredictResult
from app.services import shelf

router = APIRouter(prefix="/predict", tags=["C2 剩余天数预测"])


@router.post("", response_model=PredictResponse)
def predict(req: PredictRequest):
    today = req.today or date.today()
    results = [
        PredictResult(name=it.name, **shelf.predict(it.category, it.storage, it.opened, it.purchase_date, today, it.opened_date))
        for it in req.items
    ]
    results.sort(key=lambda r: r.remaining_days)
    return PredictResponse(results=results)
