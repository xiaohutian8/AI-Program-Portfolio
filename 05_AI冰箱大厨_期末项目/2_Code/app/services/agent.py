"""C5 AI 代理编排器：LLM 理解目标 → 选择工具 → 检查结果 → 决定下一步（参考课程 11/30 案例的工具契约）。

原则（和老师范例一致）：
- 数值只由工具产出；LLM 只负责选工具、写报告。报告里出现工具结果之外的数字 → 退回模板报告。
- 下单这类动作只生成草案（含每周上限检查），必须用户确认（/agent/approve）后才下单，下单后 30 分钟内可撤销。
- 每次运行的工具调用、输入输出、批准记录都写进 logs/agent_runs.jsonl，可审计、可复现。
- 没有 OPENAI_API_KEY 时用固定规则规划（rule_fallback），流程照样跑通。
"""
import json
import re
import time
import uuid
from datetime import date, datetime
from pathlib import Path

from app import db
from app.services import fridge, grocery, llm, rag, recipes

LOG_PATH = Path(__file__).resolve().parents[2] / "logs" / "agent_runs.jsonl"
MAX_STEPS = 6
RUNS: dict[str, dict] = {}  # 演示用：内存里保存最近的运行，等待批准

# ---------------- 工具契约（给 LLM 看的说明 = 文档里的工具契约表） ----------------
TOOL_SPECS = [
    {"type": "function", "function": {
        "name": "get_profile",
        "description": "读取用户的过敏原档案。推荐菜之前必须先调用。",
        "parameters": {"type": "object", "properties": {}, "required": []}}},
    {"type": "function", "function": {
        "name": "predict_remaining",
        "description": "计算冰箱里每样食材还能放几天（模型 + 保质期表），返回按剩余天数排序的结果。",
        "parameters": {"type": "object", "properties": {}, "required": []}}},
    {"type": "function", "function": {
        "name": "recommend_dishes",
        "description": "按临期优先规则给菜打分（临期度×2 + 覆盖率 − 0.3×缺几样），自动排除含用户过敏原的菜。需要先调用 predict_remaining。",
        "parameters": {"type": "object", "properties": {"top_n": {"type": "integer", "minimum": 1, "maximum": 3}},
                       "required": []}}},
    {"type": "function", "function": {
        "name": "ask_storage",
        "description": "查询食材保存方法（只用审核过的资料，无依据时返回不确定）。",
        "parameters": {"type": "object", "properties": {"question": {"type": "string"}}, "required": ["question"]}}},
    {"type": "function", "function": {
        "name": "draft_shopping_list",
        "description": "为某道推荐菜缺的食材生成生鲜平台下单草案（含价格、每周上限检查）。草案需要用户确认才会下单。",
        "parameters": {"type": "object", "properties": {"dish_name": {"type": "string"}}, "required": ["dish_name"]}}},
]

SYSTEM = (
    "你是 AI 冰箱大厨的代理。根据用户目标，调用工具完成任务：先读档案、算剩余天数、再推荐菜；"
    "如果推荐的第一道菜缺食材，就生成购物清单草案。用户问保存问题时调用 ask_storage。"
    "全部工具调用完成后，用简体中文写一份 3-5 句的报告。"
    "报告里的所有数字都必须来自工具结果，不能自己估算；不要说已经下单，下单草案需要用户确认。"
    "如果 predict_remaining 返回了 expired（已过期）的食材，报告第一句必须提醒用户检查后丢弃、不要食用。"
)


class Context:
    """一次运行的状态：确认后的食材、工具结果、待批准动作。"""

    def __init__(self, user_id: str, items: list[dict], today: date):
        self.user_id, self.items, self.today = user_id, fridge.resolve_items(user_id, items), today
        self.remaining: dict[str, float] = {}
        self.dishes: list[dict] = []
        self.pending: dict | None = None


def _tool_get_profile(ctx: Context, **_):
    return {"user_id": ctx.user_id, "allergens": db.load_allergens(ctx.user_id)}


def _tool_predict_remaining(ctx: Context, **_):
    out = []
    for name, p in fridge.remaining_days(ctx.items, ctx.today).items():
        ctx.remaining[name] = p["remaining_days"]
        out.append({"name": name, **p})
    return {"results": sorted(out, key=lambda r: r.get("remaining_days", 999)),
            "expired": sorted(n for n, d in ctx.remaining.items() if d < 0),
            "use_first": sorted([n for n, d in ctx.remaining.items() if 0 <= d <= recipes.SOON_DAYS],
                                key=lambda n: ctx.remaining[n])}


def _tool_recommend_dishes(ctx: Context, top_n: int = 2, **_):
    if not ctx.remaining:
        return {"error": "请先调用 predict_remaining"}
    usable = {n: d for n, d in ctx.remaining.items() if d >= 0}  # 已过期的食材不参与推荐
    top, excluded = recipes.rank(usable, set(db.load_allergens(ctx.user_id)), top_n=top_n)
    ctx.dishes = top
    return {"dishes": [{"name": d["recipe"]["name"], "uses": d["have"], "uses_soon": d["soon"],
                        "missing": d["missing"], "score": d["score"]}
                       for d in top],
            "excluded_for_allergy": excluded, "excluded_count": len(excluded)}


def _tool_ask_storage(ctx: Context, question: str = "", **_):
    r = rag.answer(question)
    return {"answer": r["answer"], "sources": r["sources"], "refused": r["refused"]}


def _tool_draft_shopping_list(ctx: Context, dish_name: str = "", **_):
    recipe = next((r for r in recipes.recipes() if r["name"] == dish_name), None)
    if recipe is None:
        return {"error": f"没有这道菜：{dish_name}"}
    missing = sorted(set(recipe["ingredients"]) - {n for n, d in ctx.remaining.items() if d >= 0})
    if not missing:
        return {"dish_name": dish_name, "missing": [], "status": "not_needed"}
    order = grocery.draft(ctx.user_id, missing, dish_name)
    ctx.pending = {"type": "order", "order_id": order["id"], "dish_name": dish_name, "items": missing,
                   "total": order["total"], "weekly_budget": order["weekly_budget"],
                   "spent_before": order["spent_before"], "status": order["status"]}
    return {"dish_name": dish_name, "missing": missing, "order_id": order["id"], "total": order["total"],
            "weekly_budget": order["weekly_budget"], "status": order["status"]}


TOOLS = {
    "get_profile": _tool_get_profile,
    "predict_remaining": _tool_predict_remaining,
    "recommend_dishes": _tool_recommend_dishes,
    "ask_storage": _tool_ask_storage,
    "draft_shopping_list": _tool_draft_shopping_list,
}


def _call_tool(ctx: Context, name: str, args: dict, steps: list) -> dict:
    t0 = time.perf_counter()
    try:
        result = TOOLS[name](ctx, **args) if name in TOOLS else {"error": f"未知工具 {name}"}
    except Exception as e:  # 工具失败不让整个代理崩溃，结果交回给代理判断
        result = {"error": f"{type(e).__name__}: {e}"}
    steps.append({"tool": name, "args": args, "result": result, "ms": round((time.perf_counter() - t0) * 1000)})
    return result


# ---------------- 报告：数值依据检查 ----------------
def _numbers(text: str) -> set[str]:
    return set(re.findall(r"\d+(?:\.\d+)?", text))


def _numbers_grounded(report: str, steps: list) -> bool:
    allowed = _numbers(json.dumps([s["result"] for s in steps], ensure_ascii=False))
    return _numbers(report) <= allowed


def _template_report(ctx: Context, steps: list) -> str:
    parts = []
    expired = sorted(n for n, d in ctx.remaining.items() if d < 0)
    if expired:
        parts.append(f"{'、'.join(expired)}已超过建议保存天数，请检查后丢弃，不要食用。")
    use_first = [f"{n}（约 {ctx.remaining[n]} 天）" for n in sorted(ctx.remaining, key=ctx.remaining.get)
                 if 0 <= ctx.remaining[n] <= recipes.SOON_DAYS]
    parts.append(f"先用：{'、'.join(use_first)}。" if use_first else "暂时没有快过期的食材。")
    if ctx.dishes:
        parts.append("推荐：" + "、".join(d["recipe"]["name"] for d in ctx.dishes) + "。")
    rec = next((s["result"] for s in steps if s["tool"] == "recommend_dishes"), {})
    if rec.get("excluded_for_allergy"):
        parts.append(f"因过敏已排除 {len(rec['excluded_for_allergy'])} 道菜。")
    if ctx.pending:
        p = ctx.pending
        if p["status"] == "over_budget":
            parts.append(f"做{p['dish_name']}还缺{'、'.join(p['items'])}，共 {p['total']} 韩元，超出每周上限 {p['weekly_budget']}，没有生成可确认的订单。")
        else:
            parts.append(f"做{p['dish_name']}还缺{'、'.join(p['items'])}，已生成下单草案（{p['total']} 韩元），等你确认。")
    ask = next((s["result"] for s in steps if s["tool"] == "ask_storage"), None)
    if ask:
        parts.append(f"保存问题：{ask['answer']}")
    return "".join(parts)


# ---------------- 规划：LLM 或固定规则 ----------------
def _plan_with_llm(ctx: Context, goal: str, steps: list) -> str | None:
    if not llm.available():
        return None
    from openai import OpenAI
    from app import cost

    client = OpenAI()
    messages = [{"role": "system", "content": SYSTEM},
                {"role": "user", "content": f"目标：{goal}\n冰箱食材：{'、'.join(i['name'] for i in ctx.items)}"}]
    for _ in range(MAX_STEPS):
        resp = client.chat.completions.create(model=llm.CHAT_MODEL, messages=messages, tools=TOOL_SPECS,
                                              temperature=0, max_tokens=500)
        cost.add_tokens(llm.CHAT_MODEL, resp.usage.prompt_tokens, resp.usage.completion_tokens)
        msg = resp.choices[0].message
        if not msg.tool_calls:
            return msg.content or ""
        messages.append({"role": "assistant", "content": msg.content, "tool_calls": [
            {"id": c.id, "type": "function", "function": {"name": c.function.name, "arguments": c.function.arguments}}
            for c in msg.tool_calls]})
        for c in msg.tool_calls:
            args = json.loads(c.function.arguments or "{}")
            result = _call_tool(ctx, c.function.name, args, steps)
            messages.append({"role": "tool", "tool_call_id": c.id, "content": json.dumps(result, ensure_ascii=False)})
    return None  # 步数用完还没结束：交给模板报告


def _plan_with_rules(ctx: Context, goal: str, steps: list) -> None:
    _call_tool(ctx, "get_profile", {}, steps)
    _call_tool(ctx, "predict_remaining", {}, steps)
    rec = _call_tool(ctx, "recommend_dishes", {"top_n": 2}, steps)
    if rec.get("dishes") and rec["dishes"][0]["missing"]:
        _call_tool(ctx, "draft_shopping_list", {"dish_name": rec["dishes"][0]["name"]}, steps)
    if any(w in goal for w in ("保存", "放多久", "能放", "冷冻", "冷藏")):
        _call_tool(ctx, "ask_storage", {"question": goal}, steps)


def run(user_id: str, goal: str, items: list[dict] | None, today: date | None = None) -> dict:
    ctx = Context(user_id, items, today or date.today())
    steps: list = []
    report = _plan_with_llm(ctx, goal, steps)
    planner = "llm"
    if report is None:
        planner = "rule_fallback" if not llm.available() else "llm_then_template"
        if planner == "rule_fallback":
            _plan_with_rules(ctx, goal, steps)
        report = _template_report(ctx, steps)
    elif not _numbers_grounded(report, steps):
        planner = "llm_report_rejected"  # 报告里有工具结果之外的数字 → 不采用
        report = _template_report(ctx, steps)

    run_id = uuid.uuid4().hex[:12]
    record = {"run_id": run_id, "ts": datetime.now().isoformat(timespec="seconds"), "user_id": user_id,
              "goal": goal, "planner": planner, "steps": steps, "report": report, "pending_action": ctx.pending}
    RUNS[run_id] = record
    _log(record)
    return record


def approve(run_id: str, approved: bool) -> dict:
    rec = RUNS.get(run_id)
    if rec is None or rec["pending_action"] is None:
        return {"run_id": run_id, "status": "no_pending_action"}
    p = rec["pending_action"]
    try:  # 批准 = 用户确认下单（带上草案金额）；驳回 = 作废草案
        order = grocery.confirm(p["order_id"], rec["user_id"], p["total"]) if approved \
            else grocery.cancel(p["order_id"], rec["user_id"])
        p["status"] = order["status"]
        p["cancel_deadline"] = order.get("cancel_deadline")
    except grocery.OrderError as e:
        p["status"], p["error"] = "failed", str(e)
    _log({"run_id": run_id, "ts": datetime.now().isoformat(timespec="seconds"), "event": "approval",
          "status": rec["pending_action"]["status"]})
    return {"run_id": run_id, "status": rec["pending_action"]["status"], "action": rec["pending_action"]}


def _log(record: dict) -> None:
    LOG_PATH.parent.mkdir(exist_ok=True)
    with LOG_PATH.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")
