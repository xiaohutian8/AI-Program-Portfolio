"""Pydantic 契约：每个端点“收什么、回什么”都在这里定义（课程 ex3 的写法）。"""
from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

Storage = Literal["fridge", "freezer", "pantry"]


# ---------- C1 识别 ----------
class Ingredient(BaseModel):
    name: str
    confidence: float = Field(ge=0, le=1)
    category: str
    allergens: list[str] = Field(description="这样食材含有的过敏原（查食材目录）")
    allergen_hit: bool = Field(description="是否命中当前用户登记的过敏原")
    needs_review: bool = Field(description="置信度 < 0.7 或命中过敏原：这一行必须由用户确认")


class RecognizeResponse(BaseModel):
    ingredients: list[Ingredient]
    allergens_found: list[str]
    needs_review: bool = Field(description="任何一行需要确认时为 true，前端必须让用户确认后才能入库")
    source: Literal["vision_llm", "manual"]


class ConfirmedItem(BaseModel):
    name: str
    category: str | None = Field(None, description="不填就按食材目录查")
    purchase_date: date
    storage: Storage = "fridge"
    opened: bool = False
    opened_date: date | None = None
    confidence: float | None = None


# ---------- 库存（结构化后的 GPT 结果） ----------
class InventorySaveRequest(BaseModel):
    user_id: str
    source: Literal["photo", "manual", "order"] = "manual"
    items: list[ConfirmedItem] = Field(min_length=1, description="用户确认后的食材")


class InventoryItem(BaseModel):
    id: int
    name: str
    category: str
    storage: Storage
    opened: bool
    purchase_date: date
    status: Literal["in_stock", "used", "discarded"]
    remaining_days: float
    low: float
    high: float
    method: Literal["model", "baseline"]
    baseline_days: float


class InventoryResponse(BaseModel):
    today: date
    items: list[InventoryItem]


class CookRequest(BaseModel):
    user_id: str
    dish_name: str
    today: date | None = None


class CookResponse(BaseModel):
    dish_name: str
    used: list[str] = Field(description="从库存里扣掉的食材")
    not_in_stock: list[str] = Field(description="菜需要但库存里没有的食材（比如刚下单还没到货）")


class WeeklyReport(BaseModel):
    week_start: date
    week_end: date
    used: int
    discarded: int
    discard_rate: float
    wasted_krw: int
    discarded_items: list[str]
    last_week_discarded: int
    last_week_wasted_krw: int
    change_krw: int = Field(description="比上周少浪费（负数）或多浪费（正数）的金额")
    in_stock_expiring: list[str] = Field(description="现在库存里 2 天内到期的食材，下周先用")


class StatusRequest(BaseModel):
    user_id: str
    status: Literal["used", "discarded"]
    when: date | None = None


# ---------- C1 推荐 ----------
class RecommendRequest(BaseModel):
    user_id: str
    items: list[ConfirmedItem] | None = Field(None, description="不传就用该用户库存里“在库”的食材")
    today: date | None = Field(None, description="演示用：假设今天是哪天（模拟过了几天）")


class ScoreDetail(BaseModel):
    urgency: float = Field(description="Σ 1/(1+剩余天数)：越临期分越高")
    coverage: float = Field(description="已有食材 / 菜需要的食材")
    missing: int = Field(description="还缺几样")


class Dish(BaseModel):
    name: str
    uses: list[str]
    uses_soon: list[str] = Field(description="用到了哪些临期食材（剩余 ≤ 2 天）")
    missing: list[str]
    score: float
    score_detail: ScoreDetail
    source: str
    explanation: str


class RecommendResponse(BaseModel):
    today: date
    expired: list[str] = Field(description="已超过建议保存天数，不参与推荐，提醒用户丢弃")
    use_first: list[str]
    remaining: dict[str, float]
    dishes: list[Dish]
    excluded_for_allergy: list[str]


# ---------- C2 /predict ----------
class PredictItem(BaseModel):
    name: str
    category: str
    purchase_date: date
    storage: Storage = "fridge"
    opened: bool = False
    opened_date: date | None = None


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


# ---------- 下单联动（模拟生鲜平台） ----------
class OrderDraftRequest(BaseModel):
    user_id: str
    dish_name: str | None = Field(None, description="按这道菜缺的食材下单")
    items: list[str] | None = Field(None, description="或者直接给要买的食材名")
    today: date | None = None


class OrderLine(BaseModel):
    name: str
    unit: str
    unit_price: int
    qty: int
    subtotal: int


class Order(BaseModel):
    id: str
    user_id: str
    dish_name: str | None
    items: list[OrderLine]
    total: int
    weekly_budget: int
    spent_before: int
    status: Literal["pending_confirm", "over_budget", "confirmed", "cancelled", "delivered"]
    platform_order_id: str | None = None
    referral_fee: int
    created_at: str
    confirmed_at: str | None = None
    cancel_deadline: str | None = None
    cancelled_at: str | None = None
    delivered_at: str | None = None


class OrderConfirmRequest(BaseModel):
    user_id: str
    expected_total: int = Field(description="用户在确认页上看到的金额；和服务器算的不一致就拒绝（防止确认了旧草案）")


class OrderCancelRequest(BaseModel):
    user_id: str


class OrderDeliverRequest(BaseModel):
    user_id: str
    today: date | None = Field(None, description="到货日（演示时钟）；到货的食材以这天为购买日入库")


# ---------- C5 /agent ----------
class AgentRunRequest(BaseModel):
    user_id: str
    goal: str = Field(min_length=2, description="用户的目标，如：今晚做什么？")
    items: list[ConfirmedItem] | None = Field(None, description="不传就用库存")
    today: date | None = None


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
    pending_action: dict | None = Field(description="需要用户确认的动作（下单草案）")


class ApproveRequest(BaseModel):
    run_id: str
    approved: bool


# ---------- C4 /profile ----------
class Profile(BaseModel):
    user_id: str = Field(min_length=1)
    allergens: list[str] = []
    weekly_budget: int = Field(30000, ge=0, description="每周生鲜下单上限（韩元）")
