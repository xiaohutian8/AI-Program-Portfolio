"""Pydantic 契约：每个端点“收什么、回什么”都在这里定义（课程 ex3 的写法）。"""

from datetime import date
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

from app.services import catalog, shelf

UserId = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=1, max_length=64, pattern=r"^[\w\-@.\u4e00-\u9fff]+$"
    ),
]
ShortName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
Question = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=500)]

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
    name: ShortName
    category: str | None = Field(None, description="不填就按食材目录查")
    purchase_date: date
    storage: Storage = "fridge"
    opened: bool = False
    opened_date: date | None = None
    confidence: float | None = Field(None, ge=0, le=1, allow_inf_nan=False)
    use_by: date | None = Field(None, description="包装上的截止日期。如早于预测值则优先采用")

    @model_validator(mode="after")
    def check_item(self):
        self.name = catalog.normalize(self.name)
        cat = catalog.category_of(self.name)
        if not cat:
            raise ValueError(f"食材目录里没有{self.name}，请从目录中选择。")
        if self.category is not None and self.category != cat:
            raise ValueError(f"{self.name}的类别与目录不符。")
        self.category = cat
        if not shelf.supported(cat, self.storage, self.opened):
            raise ValueError(f"暂不支持{self.name}在这种条件下的保存预测，请核对存放方式和开封状态。")
        if self.opened_date and (not self.opened or self.opened_date < self.purchase_date):
            raise ValueError("开封日期需填写在购买当天或之后，并标记已开封。")
        if self.use_by and self.use_by < self.purchase_date:
            raise ValueError("包装截止日期早于购买日期，请核对。")
        return self


# ---------- 库存（用户确认后的食材） ----------
class InventorySaveRequest(BaseModel):
    user_id: UserId
    source: Literal["photo", "manual"] = "manual"
    today: date | None = None
    items: list[ConfirmedItem] = Field(min_length=1, max_length=100, description="用户确认后的食材")


class OpenRequest(BaseModel):
    user_id: UserId
    opened_date: date
    today: date | None = None


class InventoryItem(BaseModel):
    id: int
    name: str
    category: str
    storage: Storage
    opened: bool
    purchase_date: date
    opened_date: date | None = None
    use_by: date | None = None
    hold_reason: str | None = None
    allergen_hit: bool = False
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
    user_id: UserId
    dish_name: ShortName
    today: date | None = None
    batch_ids: list[int] | None = Field(None, max_length=30)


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
    user_id: UserId
    status: Literal["used", "discarded"]
    when: date | None = None


# ---------- C1 推荐 ----------
class RecommendRequest(BaseModel):
    user_id: UserId
    on_hand_only: bool = False
    items: list[ConfirmedItem] | None = Field(
        None, max_length=100, description="不传就用该用户库存里“在库”的食材"
    )
    today: date | None = Field(None, description="演示用：假设今天是哪天（模拟过了几天）")


class ScoreDetail(BaseModel):
    urgency: float = Field(description="Σ 1/(1+剩余天数)：越临期分越高")
    coverage: float = Field(description="已有食材 / 菜需要的食材")
    missing: int = Field(description="还缺几样")


class Dish(BaseModel):
    name: str
    uses: list[str]
    batch_ids: list[int]
    missing_krw: int
    uses_soon: list[str] = Field(description="用到了哪些临期食材（剩余 ≤ 2 天）")
    missing: list[str]
    score: float
    score_detail: ScoreDetail
    source: str
    explanation: str
    steps: list[str]


class RecommendResponse(BaseModel):
    today: date
    expired: list[str] = Field(description="有超过估算期限的批次，同名新批次独立判断")
    withheld: list[str]
    use_first: list[str]
    remaining: dict[str, float]
    dishes: list[Dish]
    excluded_for_allergy: list[str]


class MealPlanRequest(BaseModel):
    user_id: UserId
    today: date | None = None
    dish_names: list[ShortName] = Field(default_factory=list, max_length=16)


class MealChoice(BaseModel):
    name: str
    ingredients: list[str]
    missing: list[str]
    soon: list[str]


class MealIngredient(BaseModel):
    name: str
    dishes: list[str]
    in_stock: bool
    soon: bool
    unit: str
    price: int


class MealPlan(BaseModel):
    choices: list[MealChoice]
    selected: list[str]
    excluded_count: int
    ingredients: list[MealIngredient]
    total: int
    available: int


# ---------- C2 /predict ----------
class PredictItem(ConfirmedItem):
    pass


class PredictRequest(BaseModel):
    items: list[PredictItem] = Field(min_length=1, max_length=100)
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
    question: Question


class AskResponse(BaseModel):
    answer: str
    sources: list[str]
    links: list[str] = Field(default_factory=list)
    refused: bool = Field(description="检索不到依据时拒答，answer 为“不确定”")
    top_score: float


# ---------- 下单联动（模拟生鲜平台） ----------
class OrderDraftRequest(BaseModel):
    user_id: UserId
    dish_name: ShortName | None = Field(None, description="按这道菜缺的食材下单")
    items: list[ShortName] | None = Field(
        None, min_length=1, max_length=50, description="或直接给要买的食材名"
    )

    today: date | None = None

    @model_validator(mode="after")
    def one_source(self):
        if bool(self.dish_name) == bool(self.items):
            raise ValueError("请单独提供菜名或采购清单。")
        return self


class MealDraftRequest(BaseModel):
    model_config = {"extra": "forbid"}
    user_id: UserId
    today: date | None = None
    dish_names: list[ShortName] = Field(min_length=1, max_length=16)
    expected_items: list[ShortName] = Field(min_length=1, max_length=50)
    expected_total: int = Field(ge=0, strict=True)


class OrderLine(BaseModel):
    name: str
    unit: str
    unit_price: int
    qty: int
    subtotal: int


class Order(BaseModel):
    id: str
    user_id: UserId
    dish_name: str | None
    dish_names: list[str] | None = None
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
    user_id: UserId
    expected_total: int = Field(
        ge=0,
        strict=True,
        description="用户在确认页上看到的金额；和服务器算的不一致就拒绝（防止确认了旧草案）",
    )


class OrderCancelRequest(BaseModel):
    user_id: UserId


class OrderDeliverRequest(BaseModel):
    user_id: UserId
    today: date | None = Field(None, description="到货日（演示时钟）；到货的食材以这天为购买日入库")


# ---------- C5 /agent ----------
class AgentRunRequest(BaseModel):
    user_id: UserId
    goal: Question = Field(description="用户的目标，如：今晚做什么？")
    items: list[ConfirmedItem] | None = Field(None, max_length=100, description="不传就用库存")
    today: date | None = None


class AgentStep(BaseModel):
    tool: str
    args: dict
    result: dict
    ms: int


class AgentRunResponse(BaseModel):
    run_id: str
    planner: Literal["llm", "rule_fallback"]
    steps: list[AgentStep]
    report: str
    pending_action: dict | None = Field(description="需要用户确认的动作（下单草案）")


class ApproveRequest(BaseModel):
    run_id: ShortName
    user_id: UserId
    approved: bool = Field(strict=True)
    expected_total: int | None = Field(None, ge=0, strict=True)

    @model_validator(mode="after")
    def require_amount(self):
        if self.approved and self.expected_total is None:
            raise ValueError("批准时须提交界面上显示的金额。")
        return self


# ---------- C4 /profile ----------
class Profile(BaseModel):
    user_id: UserId
    allergens: list[ShortName] = Field(default_factory=list, max_length=30)
    weekly_budget: int = Field(
        30000, ge=0, le=1_000_000_000, strict=True, description="每周生鲜下单上限（韩元）"
    )

    @field_validator("allergens")
    @classmethod
    def normalize_tags(cls, values):
        return catalog.normalize_allergens(values)
