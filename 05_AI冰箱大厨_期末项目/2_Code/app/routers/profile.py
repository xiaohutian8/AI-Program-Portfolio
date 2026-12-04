"""C4 用户档案：保存过敏原。F4 的过敏过滤从这里读数据。"""
from fastapi import APIRouter

from app import db
from app.schemas import Profile

router = APIRouter(prefix="/profile", tags=["C4 档案"])


@router.post("", response_model=Profile)
def save(profile: Profile):
    db.save_profile(profile.user_id, profile.allergens)
    return profile


@router.get("/{user_id}", response_model=Profile)
def get(user_id: str):
    return Profile(user_id=user_id, allergens=db.load_allergens(user_id))
