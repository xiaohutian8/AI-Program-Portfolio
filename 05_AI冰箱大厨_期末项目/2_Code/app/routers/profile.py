"""C4 用户档案：过敏原 + 每周下单上限。过敏过滤和消费上限都从这里读数据。"""
from fastapi import APIRouter

from app import db
from app.schemas import Profile

router = APIRouter(prefix="/profile", tags=["C4 档案"])


@router.post("", response_model=Profile)
def save(profile: Profile):
    db.save_profile(profile.user_id, profile.allergens, profile.weekly_budget)
    return profile


@router.get("/{user_id}", response_model=Profile)
def get(user_id: str):
    return Profile(**db.load_profile(user_id))
