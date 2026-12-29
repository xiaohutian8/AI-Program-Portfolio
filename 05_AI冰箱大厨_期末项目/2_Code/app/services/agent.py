"""C5 有界的工具规划。DeepSeek 只读用户输入与公共目录，无需上传库存、过敏档案或订单。"""

import json
import re
import time
import uuid
from datetime import date, datetime
from pathlib import Path

from app import db
from app.services import catalog, fridge, grocery, llm, rag, recipes

LOG_PATH = Path(__file__).resolve().parents[2] / "logs" / "agent_runs.jsonl"
STORAGE_WORDS = ("保存", "放多久", "能放", "放几天", "保鲜", "储存", "冷冻", "冷藏", "解冻", "过敏")
MEAL_WORDS = ("推荐", "做什么", "做啥", "吃什么", "吃啥", "菜谱", "做饭", "菜单", "配菜")
LOCAL_ONLY = r"只用|只吃现有|不出门|不花钱|零采购|不想买|不买|不用买|别买|无需购买|不补货|不采购"
SHOP = r"补货|采购|购物清单|购物单|买菜|买什么|买点|要买|下单|列.{0,5}清单"
NO_ACTION = r"不|别|无需|免|拒绝|取消|禁止|只看|只想知道|不要|仅供|先问|能不能|可否"
MODES = {"storage", "inventory", "dishes", "storage_dishes"}


def _requested_count(goal: str) -> int | None:
    match = re.search(r"([一两二三123])\s*道", goal)
    if not match:
        return None
    return {"一": 1, "两": 2, "二": 2, "三": 3, "1": 1, "2": 2, "3": 3}[match[1]]


def _plan(goal: str) -> tuple[dict, str]:
    """只允许选择只读工具和筛选参数。购买意图单独由本机判断。"""
    storage = any(w in goal for w in STORAGE_WORDS)
    meal = any(w in goal for w in MEAL_WORDS) or bool(re.search(SHOP, goal))
    mode = "storage_dishes" if storage and meal else "storage" if storage else "dishes"
    if not storage and not meal and any(w in goal for w in ("快过期", "库存", "临期", "先用什么", "还剩")):
        mode = "inventory"
    names = list(catalog.ingredients())
    dishes = [r["name"] for r in recipes.recipes()]
    plan = {
        "mode": mode,
        "limit": _requested_count(goal) or 2,
        "on_hand": bool(re.search(LOCAL_ONLY, goal)),
        "focus": "",
        "exclude": [],
    }
    for alias, name in catalog.ALIASES.items():
        goal = goal.replace(alias, name)
    meal_goal = goal
    if storage and meal:
        meal_goal = " ".join(
            q
            for q in re.split(r"[？?。！!，,；;]", goal)
            if any(w in q for w in MEAL_WORDS) or re.search(SHOP, q)
        )
    for n in dishes + names:
        if n not in meal_goal:
            continue
        if re.search(r"(?:不吃|不想吃|不要|别用|不加|不用|去掉|排除|不含)" + re.escape(n), goal):
            plan["exclude"].append(n)
        elif not plan["focus"]:
            plan["focus"] = n
    # 纯资料问答已有独立的选段步骤，避免把相同问题重复提交。
    if mode == "storage":
        return plan, "rule_fallback"
    result = llm.chat_json(
        "理解目标，选择查询库存 inventory、推荐 dishes、资料问答 storage 或同时问答和推荐 storage_dishes。"
        "只用现有食材时 on_hand 为 true。focus 是用户指定的食材或菜名，没有时为空。exclude 是明确不想要的食材。"
        "只能选目录原词。limit 为 1 至 3，默认 2。只输出 JSON，示例 "
        '{"mode":"dishes","on_hand":false,"limit":2,"focus":"","exclude":[]}。'
        "目录 " + "、".join(names + dishes),
        goal,
        max_tokens=180,
    )
    if not result or not isinstance(result.get("mode"), str) or result["mode"] not in MODES:
        return plan, "rule_fallback"
    if not storage and not meal:
        plan["mode"] = result["mode"]
    if not _requested_count(goal) and type(result.get("limit")) is int and 1 <= result["limit"] <= 3:
        plan["limit"] = result["limit"]
    if result.get("on_hand") is True:
        plan["on_hand"] = True
    focus = result.get("focus")
    if isinstance(focus, str) and focus in names + dishes and focus in meal_goal:
        plan["focus"] = focus
    if isinstance(result.get("exclude"), list):
        for name in result["exclude"]:
            if name in names and name in goal and name not in plan["exclude"]:
                plan["exclude"].append(name)
    return plan, "llm"


def _numbers_grounded(report: str, steps: list) -> bool:
    def numbers(text):
        return set(re.findall(r"\d+(?:\.\d+)?", text))

    return numbers(report) <= numbers(json.dumps([s["result"] for s in steps], ensure_ascii=False))


def _log(event: str, run_id: str, **fields) -> None:
    try:
        LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        with LOG_PATH.open("a", encoding="utf-8") as f:
            f.write(
                json.dumps(
                    {
                        "ts": datetime.now().isoformat(timespec="seconds"),
                        "event": event,
                        "trace": run_id[:8],
                        **fields,
                    },
                    ensure_ascii=False,
                )
                + "\n"
            )
    except OSError:
        pass


def run(user_id: str, goal: str, items: list[dict] | None, today: date | None = None) -> dict:
    day = today or date.today()
    for item in items or []:
        fridge.check_dates(item, day)
    run_id = uuid.uuid4().hex
    steps, parts, pending = [], [], None
    plan, planner = _plan(goal)

    def step(name, started, result, **args):
        steps.append(
            {
                "tool": name,
                "args": args,
                "result": result,
                "ms": round((time.perf_counter() - started) * 1000),
            }
        )

    if plan["mode"] != "storage":
        t = time.perf_counter()
        tags = db.load_allergens(user_id)
        step("get_profile", t, {"allergens": tags})
        t = time.perf_counter()
        state = fridge.Snapshot(fridge.resolve_items(user_id, items), day, set(tags))
        step(
            "predict_remaining",
            t,
            {
                "remaining": state.usable,
                "expired": state.expired,
                "withheld": state.withheld,
                "use_first": state.soon,
            },
        )
        if state.expired:
            parts.append("、".join(state.expired) + "有超过估算期限的批次，已排除这些批次。")
        if state.withheld:
            parts.append("、".join(state.withheld) + "有批次被暂时排除，请核对库存及过敏档案。")
        if state.soon:
            soon = "、".join(f"{n}（约 {state.usable[n]} 天）" for n in state.soon)
            parts.append(f"优先查看{soon}。")
        elif not state.rows:
            parts.append("冰箱里还没有食材，请先确认入库。")
        elif plan["mode"] == "inventory":
            parts.append("目前没有可优先使用的临期食材。")
        if plan["mode"] == "inventory" and state.usable:
            parts.append("可参与推荐的食材有" + "、".join(state.usable) + "。")
        if plan["mode"] in ("dishes", "storage_dishes"):
            t = time.perf_counter()
            ranked, excluded = recipes.rank(
                state.usable, state.allergens, len(recipes.recipes()), plan["on_hand"]
            )
            focus, avoid = plan["focus"], set(plan["exclude"])
            selected = []
            for d in ranked:
                keywords = {d["recipe"]["name"], *d["recipe"]["ingredients"]}
                if avoid & keywords or (focus and focus not in keywords):
                    continue
                selected.append(
                    {
                        "name": d["recipe"]["name"],
                        "uses": d["have"],
                        "uses_soon": d["soon"],
                        "missing": d["missing"],
                        "score": d["score"],
                    }
                )
                if len(selected) == plan["limit"]:
                    break
            step(
                "recommend_dishes",
                t,
                {"dishes": selected, "excluded_for_allergy": excluded, "excluded_count": len(excluded)},
                on_hand_only=plan["on_hand"],
                focus=focus,
            )
            if selected:
                desc = [
                    d["name"]
                    + ("（还缺" + "、".join(d["missing"]) + "）" if d["missing"] else "（主料齐全）")
                    for d in selected
                ]
                parts.append("推荐" + "、".join(desc) + "。")
            elif state.rows:
                parts.append("当前没有符合条件的菜，请核对食材或调整筛选条件。")
            if excluded:
                parts.append(f"已按过敏档案排除 {len(excluded)} 道菜。")

            # 仅按用户原话决定是否合并采购，模型返回的推荐数量不能单独扩大采购范围。
            wants_list = re.search(SHOP, goal) and not re.search(NO_ACTION, goal) and not plan["on_hand"]
            combine = (_requested_count(goal) or 1) > 1 or re.search(r"合并|一起买|一起采购", goal)
            chosen = (
                selected
                if combine and not re.search(r"只买|仅买|只给|只为|第一道|首选", goal)
                else selected[:1]
            )
            missing = list(dict.fromkeys(n for d in chosen for n in d["missing"]))
            if missing and wants_list:
                dish_names = [d["name"] for d in chosen]
                name = "、".join(dish_names)
                t = time.perf_counter()
                if len(chosen) > 1:
                    order = grocery.draft(
                        user_id,
                        dish_names=dish_names,
                        expected_items=missing,
                        expected_total=grocery.estimate(missing),
                        today=day,
                        source_items=items,
                        run_id=run_id,
                    )
                    parts.append("已合并缺料，每种按一份模拟包装计价，请核对共用食材的份量。")
                else:
                    order = grocery.draft(
                        user_id, dish_name=name, today=day, source_items=items, run_id=run_id
                    )
                pending = {
                    "type": "order",
                    "order_id": order["id"],
                    "dish_name": name,
                    "items": [line["name"] for line in order["items"]],
                    "total": order["total"],
                    "weekly_budget": order["weekly_budget"],
                    "spent_before": order["spent_before"],
                    "status": order["status"],
                }
                step("draft_shopping_list", t, pending, dish_name=name)
                message = (
                    "超出近 7 天预算，暂不能确认"
                    if order["status"] == "over_budget"
                    else "等你核对金额后再确认"
                )
                parts.append(f"{name}的模拟采购草案共 ₩{order['total']}，{message}。")

    if plan["mode"] in ("storage", "storage_dishes"):
        t = time.perf_counter()
        answer = rag.answer(goal)
        step("ask_storage", t, answer)
        parts.append(answer["answer"])

    _log("run", run_id, planner=planner, tools=[s["tool"] for s in steps], draft=bool(pending))
    return {
        "run_id": run_id,
        "planner": planner,
        "steps": steps,
        "report": "".join(parts),
        "pending_action": pending,
    }


def approve(run_id: str, user_id: str, approved: bool, expected_total: int | None) -> dict:
    order_id = db.agent_order_id(run_id, user_id)
    if not order_id:
        raise grocery.OrderError(404, "没有这张待处理的草案。")
    if approved:
        if expected_total is None:
            raise grocery.OrderError(422, "批准时须提交界面上显示的金额。")
        order = grocery.confirm(order_id, user_id, expected_total)
    else:
        order = grocery.cancel(order_id, user_id, draft_only=True)
    _log("approval", run_id, status=order["status"])
    return {
        "run_id": run_id,
        "status": order["status"],
        "action": {
            "order_id": order_id,
            "status": order["status"],
            "total": order["total"],
            "cancel_deadline": order.get("cancel_deadline"),
        },
    }
