"""用户档案仅保存在本机。"""

from fastapi import APIRouter, HTTPException

from app import db
from app.schemas import Profile, UserId
from app.services import catalog

router = APIRouter(prefix="/profile", tags=["C4 档案"])


@router.post("", response_model=Profile)
def save(profile: Profile):
    unknown = set(profile.allergens) - set(catalog.allergen_tags())
    if unknown:
        raise HTTPException(
            422, "当前目录不支持这些过敏原，请另行核对食品标签：" + "、".join(sorted(unknown))
        )
    db.save_profile(profile.user_id, profile.allergens, profile.weekly_budget)
    return profile


@router.get("/{user_id}", response_model=Profile)
def get(user_id: UserId):
    return Profile(**db.load_profile(user_id))
