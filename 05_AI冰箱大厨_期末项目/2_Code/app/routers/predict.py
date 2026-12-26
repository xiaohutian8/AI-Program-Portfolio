"""C2 剩余天数只使用本地模型与表格。"""

from datetime import date

from fastapi import APIRouter, HTTPException

from app.schemas import PredictRequest, PredictResponse, PredictResult
from app.services import fridge

router = APIRouter(prefix="/predict", tags=["C2 剩余天数预测"])


@router.post("", response_model=PredictResponse)
def predict(req: PredictRequest):
    today = req.today or date.today()
    results = []
    for item in req.items:
        row = item.model_dump()
        try:
            fridge.check_dates(row, today)
        except ValueError as e:
            raise HTTPException(422, str(e)) from e
        results.append(PredictResult(**fridge.assess(row, today, set())))
    return PredictResponse(results=sorted(results, key=lambda r: r.remaining_days))
