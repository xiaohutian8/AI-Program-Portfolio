"""C1 /advise：照片 → 食材清单（置信度、needs_review、过敏原标记）→ 用户确认 → 入库；再按库存推荐 2 道菜。

  1. POST /advise/recognize  照片（或手动输入）→ 每一行：置信度、类别、过敏原、是否命中、是否需要确认
  2. 用户确认后 POST /inventory 入库（见 inventory.py）
  3. POST /advise/recommend  库存（或请求里的食材）→ 临期提醒 + 2 道菜（临期优先、排除过敏菜、附来源）
"""
from datetime import date

from fastapi import APIRouter, File, Form, HTTPException, UploadFile

from app import db
from app.schemas import Dish, Ingredient, RecognizeResponse, RecommendRequest, RecommendResponse, ScoreDetail
from app.services import catalog, fridge, recipes, vision

router = APIRouter(prefix="/advise", tags=["C1 识别与推荐"])


@router.post("/recognize", response_model=RecognizeResponse)
async def recognize(
    user_id: str = Form(...),
    photo: UploadFile | None = File(None),
    manual: str | None = Form(None, description="没有照片时手动输入，用逗号分隔，如：番茄,鸡蛋"),
):
    if photo is not None and photo.filename:
        items = vision.recognize_photo(await photo.read(), photo.content_type or "image/jpeg")
        if items is None:
            raise HTTPException(503, "视觉识别不可用（未配置 OPENAI_API_KEY），请改用手动输入。")
        source = "vision_llm"
    elif manual:
        known = catalog.ingredients()
        names = [n.strip() for n in manual.replace("，", ",").split(",") if n.strip()]
        unknown = [n for n in names if n not in known]
        if unknown:
            raise HTTPException(422, f"食材目录里没有：{'、'.join(unknown)}")
        items = [{"name": n, "confidence": 1.0} for n in dict.fromkeys(names)]
        source = "manual"
    else:
        raise HTTPException(400, "请上传照片或手动输入食材。")

    user_allergens = set(db.load_allergens(user_id))
    rows = []
    for i in items:
        allergens = catalog.allergens_of(i["name"])
        hit = bool(set(allergens) & user_allergens)
        rows.append(Ingredient(name=i["name"], confidence=i["confidence"], category=catalog.category_of(i["name"]),
                               allergens=allergens, allergen_hit=hit,
                               needs_review=hit or i["confidence"] < vision.REVIEW_THRESHOLD))
    found = sorted({a for r in rows for a in r.allergens} & user_allergens)
    return RecognizeResponse(ingredients=rows, allergens_found=found,
                             needs_review=any(r.needs_review for r in rows), source=source)


@router.post("/recommend", response_model=RecommendResponse)
def recommend(req: RecommendRequest):
    today = req.today or date.today()
    try:
        items = fridge.resolve_items(req.user_id, [i.model_dump() for i in req.items] if req.items else None)
    except ValueError as e:
        raise HTTPException(422, str(e))
    if not items:
        raise HTTPException(404, "库存是空的：请先识别食材并确认入库。")
    pred = fridge.remaining_days(items, today)
    rem = {n: p["remaining_days"] for n, p in pred.items()}
    usable = {n: d for n, d in rem.items() if d >= 0}  # 已过期的食材不参与推荐
    top, excluded = recipes.rank(usable, set(db.load_allergens(req.user_id)))
    dishes = [
        Dish(name=d["recipe"]["name"], uses=d["have"], uses_soon=d["soon"], missing=d["missing"], score=d["score"],
             score_detail=ScoreDetail(**d["detail"]), source=d["recipe"]["source"],
             explanation=recipes.explain(d, usable))
        for d in top
    ]
    return RecommendResponse(
        today=today,
        expired=sorted(n for n, d in rem.items() if d < 0),
        use_first=sorted((n for n, d in usable.items() if d <= recipes.SOON_DAYS), key=lambda n: usable[n]),
        remaining=dict(sorted(rem.items(), key=lambda kv: kv[1])),
        dishes=dishes,
        excluded_for_allergy=excluded,
    )
