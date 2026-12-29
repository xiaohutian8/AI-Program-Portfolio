"""图片或手动录入只返回候选项，明确确认后才存入库存。"""

import re
from datetime import date
from typing import Annotated

from fastapi import APIRouter, File, Form, HTTPException, UploadFile

from app import db
from app.schemas import (
    Dish,
    Ingredient,
    MealPlan,
    MealPlanRequest,
    RecognizeResponse,
    RecommendRequest,
    RecommendResponse,
    UserId,
)
from app.services import catalog, fridge, grocery, recipes, vision

router = APIRouter(prefix="/advise", tags=["C1 识别与推荐"])


@router.post("/recognize", response_model=RecognizeResponse)
def recognize(
    user_id: Annotated[UserId, Form()],
    photo: Annotated[UploadFile | None, File()] = None,
    manual: Annotated[str | None, Form(max_length=1000)] = None,
):
    has_photo = photo is not None and bool(photo.filename)
    if has_photo and manual and manual.strip():
        raise HTTPException(422, "请选择照片或手动输入其中一种方式。")
    if has_photo:
        raw = photo.file.read(vision.MAX_BYTES + 1)
        if len(raw) > vision.MAX_BYTES:
            raise HTTPException(413, "照片不能超过 8 MB。")
        try:
            items = vision.recognize_photo(raw)
        except ValueError as e:
            raise HTTPException(422, str(e)) from e
        if items is None:
            raise HTTPException(503, "DeepSeek 照片识别暂时不可用，请核对后端配置或切换到手动输入。")
        if not items:
            raise HTTPException(422, "没有认出目录里的食材。可以换一张清晰照片或手动选择。")
        source = "vision_llm"
    else:
        names = [catalog.normalize(n) for n in re.split(r"[\s,，、;；/]+", manual or "") if n]
        if not names:
            raise HTTPException(400, "请上传照片或输入食材。")
        unknown = [n for n in names if n not in catalog.ingredients()]
        if unknown:
            raise HTTPException(422, "目录中找不到" + "、".join(unknown) + "，请从下方选择。")
        items = [{"name": n, "confidence": 1.0} for n in dict.fromkeys(names)]
        source = "manual"

    user_allergens = set(db.load_allergens(user_id))
    rows = []
    for i in items:
        name, confidence = i["name"], i["confidence"]
        if not isinstance(name, str) or not isinstance(confidence, (int, float)):
            raise HTTPException(422, "请重新核对识别结果。")
        category = catalog.category_of(name)
        if not category:
            raise HTTPException(422, "目录中找不到这项食材，请重新选择。")
        allergens = catalog.allergens_of(name)
        hit = bool(set(allergens) & user_allergens)
        rows.append(
            Ingredient(
                name=name,
                confidence=confidence,
                category=category,
                allergens=allergens,
                allergen_hit=hit,
                needs_review=hit or confidence < vision.REVIEW_THRESHOLD,
            )
        )
    found = sorted({a for r in rows for a in r.allergens} & user_allergens)
    return RecognizeResponse(
        ingredients=rows, allergens_found=found, needs_review=any(r.needs_review for r in rows), source=source
    )


@router.post("/recommend", response_model=RecommendResponse)
def recommend(req: RecommendRequest):
    today = req.today or date.today()
    items = [i.model_dump() for i in req.items] if req.items is not None else None
    try:
        state = fridge.snapshot(req.user_id, today, items)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    if not state.rows:
        raise HTTPException(404, "冰箱里还没有食材，请先确认入库。")
    top, excluded = recipes.rank(state.usable, state.allergens, on_hand_only=req.on_hand_only)
    dishes = [
        Dish(
            name=d["recipe"]["name"],
            uses=d["have"],
            batch_ids=state.batch_ids(d["have"]),
            uses_soon=d["soon"],
            missing=d["missing"],
            score=d["score"],
            score_detail=d["detail"],
            missing_krw=grocery.estimate(d["missing"]),
            source=d["recipe"]["source"],
            steps=d["recipe"]["steps"],
            explanation=recipes.explain(d, state.usable),
        )
        for d in top
    ]
    return RecommendResponse(
        today=today,
        expired=state.expired,
        withheld=state.withheld,
        use_first=state.soon,
        remaining=state.usable,
        dishes=dishes,
        excluded_for_allergy=excluded,
    )


@router.post("/meal-plan", response_model=MealPlan)
def meal_plan(req: MealPlanRequest):
    """在库食材和菜单共用同一套筛选规则。预览不创建订单。"""
    return grocery.meal_plan(req.user_id, req.dish_names, req.today or date.today())
