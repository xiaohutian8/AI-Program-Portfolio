"""C1 /advise：F1 拍照识别 → 用户确认 → 推荐菜。

流程分两步，中间必须有人工确认（评分 B2 的“人工确认环节”）：
  1. POST /advise/recognize  照片（或手动输入）→ 食材清单 + needs_review
  2. POST /advise/recommend  用户勾选确认后的清单 → 先用哪些 + 2 道菜
"""
from datetime import date

from fastapi import APIRouter, File, Form, HTTPException, UploadFile

from app import db
from app.schemas import Dish, Ingredient, RecognizeResponse, RecommendRequest, RecommendResponse
from app.services import catalog, recipes, shelf, vision

router = APIRouter(prefix="/advise", tags=["C1 冰箱建议"])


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
        items = [{"name": n, "confidence": 1.0} for n in names]
        source = "manual"
    else:
        raise HTTPException(400, "请上传照片或手动输入食材。")

    user_allergens = set(db.load_allergens(user_id))
    found = sorted({a for i in items for a in catalog.allergens_of(i["name"])} & user_allergens)
    return RecognizeResponse(
        ingredients=[Ingredient(**i) for i in items],
        allergens_found=found,
        needs_review=vision.needs_review(items, found),
        source=source,
    )


@router.post("/recommend", response_model=RecommendResponse)
def recommend(req: RecommendRequest):
    today = date.today()
    unknown = [it.name for it in req.items if not (it.category or catalog.category_of(it.name))]
    if unknown:
        raise HTTPException(422, f"无法确定类别：{'、'.join(unknown)}")
    remaining = {
        it.name: shelf.predict(it.category or catalog.category_of(it.name), it.storage, it.opened,
                               it.purchase_date, today)["remaining_days"]
        for it in req.items
    }
    usable = {n for n, d in remaining.items() if d >= 0}  # 已过期的食材不参与推荐
    use_soon = {n for n in usable if remaining[n] <= recipes.SOON_DAYS}
    top, excluded = recipes.rank(usable, use_soon, set(db.load_allergens(req.user_id)))
    dishes = [
        Dish(name=d["recipe"]["name"], uses=d["have"], uses_soon=d["soon"], score=d["score"],
             source=d["recipe"]["source"], explanation=recipes.explain(d))
        for d in top
    ]
    return RecommendResponse(
        expired=sorted(n for n, d in remaining.items() if d < 0),
        use_first=sorted(use_soon, key=lambda n: remaining[n]),
        dishes=dishes,
        excluded_for_allergy=excluded,
    )
