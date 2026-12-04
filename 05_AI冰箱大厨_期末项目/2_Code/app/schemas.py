"""Pydantic 契约：每个端点“收什么、回什么”都在这里定义（课程 ex3 的写法）。"""
from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

Storage = Literal["fridge", "freezer", "pantry"]


# ---------- C1 /advise ----------
class Ingredient(BaseModel):
    name: str
    confidence: float = Field(ge=0, le=1)


class RecognizeResponse(BaseModel):
    ingredients: list[Ingredient]
    allergens_found: list[str]
    needs_review: bool = Field(description="有低置信度食材或命中过敏原时为 true，前端必须让用户确认")
    source: Literal["vision_llm", "manual"]


class ConfirmedItem(BaseModel):
    name: str
    category: str | None = Field(None, description="不填就按食材目录查")
    purchase_date: date
    storage: Storage = "fridge"
    opened: bool = False


class RecommendRequest(BaseModel):
    user_id: str
    items: list[ConfirmedItem] = Field(min_length=1, description="用户勾选确认后的食材")


class Dish(BaseModel):
    name: str
    uses: list[str]
    uses_soon: list[str] = Field(description="用到了哪些快过期的食材")
    score: float
    source: str
    explanation: str


class RecommendResponse(BaseModel):
    expired: list[str] = Field(description="已超过建议保存天数，不参与推荐，提醒用户丢弃")
    use_first: list[str]
    dishes: list[Dish]
    excluded_for_allergy: list[str]


# ---------- C2 /predict ----------
class PredictItem(BaseModel):
    name: str
    category: str
    purchase_date: date
    storage: Storage = "fridge"
    opened: bool = False


class PredictRequest(BaseModel):
    items: list[PredictItem] = Field(min_length=1)
    today: date | None = None


class PredictResult(BaseModel):
    name: str
    remaining_days: float
    low: float
    high: float
    method: Literal["model", "baseline"]
    baseline_days: float


class PredictResponse(BaseModel):
    results: list[PredictResult]


# ---------- C3 /ask ----------
class AskRequest(BaseModel):
    question: str = Field(min_length=2)


class AskResponse(BaseModel):
    answer: str
    sources: list[str]
    refused: bool = Field(description="检索不到依据时拒答，answer 为“不确定”")
    top_score: float


# ---------- C5 /agent ----------
class AgentRunRequest(BaseModel):
    user_id: str
    goal: str = Field(min_length=2, description="用户的目标，如：今晚做什么？")
    items: list[ConfirmedItem] = Field(min_length=1, description="用户确认后的冰箱食材")


class AgentStep(BaseModel):
    tool: str
    args: dict
    result: dict
    ms: int


class AgentRunResponse(BaseModel):
    run_id: str
    planner: str = Field(description="llm = LLM 规划；rule_fallback = 无 Key 时的固定规则；llm_report_rejected = 报告数字不符被退回模板")
    steps: list[AgentStep]
    report: str
    pending_action: dict | None = Field(description="需要用户批准的动作（购物清单草案）")


class ApproveRequest(BaseModel):
    run_id: str
    approved: bool


# ---------- C4 /profile ----------
class Profile(BaseModel):
    user_id: str = Field(min_length=1)
    allergens: list[str] = []
