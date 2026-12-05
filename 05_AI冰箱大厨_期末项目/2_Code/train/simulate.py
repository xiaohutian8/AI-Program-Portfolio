"""合成数据模拟器：按我们定义的业务流程，模拟“一次性大量采购、经常扔掉食材的单人家庭”。

每个家庭 180 天：每隔几天集中采购一次 → 每天有一定概率做饭、用掉 1–3 样食材 →
没用掉的食材到真实坏掉那天被扔掉。全部假设写在 ASSUMPTIONS 里，文档第 08 节原样引用。

同一批家庭、同一批采购，可以换不同的“用哪样食材”策略重跑，用来比较扔掉率：
  habit          现状：凭习惯随手拿（随机）
  urgency_first  用我们的服务：先用预测剩余天数最少的（预测来自保质期表或 XGBoost）
"""
import csv
import math
import random
import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app.services import catalog  # noqa: E402
from app.services.shelf import baseline_total_days, shelf_table  # noqa: E402

ASSUMPTIONS = {
    "家庭": "单人家庭 80 户，模拟 2026-06-01 起 180 天",
    "采购": "每户每 6–10 天集中采购一次，每次 6–12 样；50% 的采购通过生鲜平台下单，其余线下",
    "做饭": "每天做饭概率 45%–65%（每户固定），每次用掉 1–3 样食材；每样食材一次用完",
    "保存方式": "肉类 / 海鲜 30% 直接冷冻；面包 70%、酱料 50% 常温；其余冷藏",
    "类别差异": "真实可放天数 = 保质期表 × 类别系数：叶菜 0.7、海鲜 0.8、豆腐 0.85、生肉 0.9、奶酪 1.2、鸡蛋 1.1、其余 0.95",
    "季节": "6–8 月冷藏 / 常温食材 × 0.85（天热、冰箱开关频繁）；冷冻不受影响",
    "开封": "牛奶、酸奶、奶酪、面包、酱料、豆腐在购买后 0–3 天开封；开封后剩余天数按表里“开封后冷藏”天数 × 类别系数，没有该值的类别 × 0.85",
    "家庭差异": "每户冰箱温度习惯不同：系数 ~ N(1, 0.07)；每件食材再乘 lognormal(0, 0.15) 随机波动",
    "扔掉": "食材在真实坏掉当天或第二天被发现并扔掉；扔掉日 − 购买日 = 模型训练标签",
}

CATEGORY_FACTOR = {"leafy_veg": 0.7, "raw_seafood": 0.8, "tofu": 0.85, "raw_meat": 0.9, "raw_poultry": 0.9,
                   "cheese": 1.2, "egg": 1.1}
OPENABLE = {"milk", "yogurt", "cheese", "bread", "sauce", "tofu"}
START = date(2026, 6, 1)
DAYS = 180


def prices() -> dict[str, int]:
    with (ROOT / "data" / "grocery_prices_MOCK.csv").open(encoding="utf-8") as f:
        return {r["name"]: int(r["price_krw"]) for r in csv.DictReader(f)}


def _storage(rng: random.Random, cat: str) -> str:
    if cat in ("raw_meat", "raw_poultry", "raw_seafood") and rng.random() < 0.3:
        return "freezer"
    if cat == "bread" and rng.random() < 0.7:
        return "pantry"
    if cat == "sauce" and rng.random() < 0.5:
        return "pantry"
    return "fridge"


def _true_total(rng: random.Random, cat: str, storage: str, opened: bool, open_delay: int, month: int, hh: float):
    row = shelf_table()[cat]
    f = CATEGORY_FACTOR.get(cat, 0.95)
    season = 0.85 if month in (6, 7, 8) and storage != "freezer" else 1.0
    noise = math.exp(rng.gauss(0, 0.15))
    total = (row.get(storage) or row["fridge"]) * f * season * hh * noise
    if opened:
        after = (row["opened_fridge"] * f * noise) if (storage == "fridge" and row.get("opened_fridge")) \
            else (total - open_delay) * 0.85
        total = min(total, open_delay + after)
    return max(0.5, total)


def _purchases(seed: int = 7) -> list[dict]:
    """先生成所有家庭的采购（和用哪样食材的策略无关），保证不同策略比较的是同一批食材。"""
    rng = random.Random(seed)
    names = list(catalog.ingredients())
    weights = [3 if catalog.category_of(n) in ("vegetable", "leafy_veg", "egg", "tofu") else 1 for n in names]
    price = prices()
    items, orders, households = [], [], []
    for h in range(80):
        hh = {"household_id": f"H{h:03d}", "interval": rng.randint(6, 10), "cook_prob": round(rng.uniform(0.45, 0.65), 2),
              "fridge_factor": round(rng.gauss(1, 0.07), 3)}
        households.append(hh)
        day = rng.randint(0, hh["interval"] - 1)
        while day < DAYS:
            pd_ = START + timedelta(days=day)
            basket = rng.choices(names, weights=weights, k=rng.randint(6, 12))
            basket = list(dict.fromkeys(basket))  # 同一次不重复买
            online = rng.random() < 0.5
            for n in basket:
                cat = catalog.category_of(n)
                storage = _storage(rng, cat)
                opened = cat in OPENABLE and storage == "fridge"
                open_delay = rng.randint(0, 3) if opened else -1
                true_total = _true_total(rng, cat, storage, opened, max(open_delay, 0), pd_.month, hh["fridge_factor"])
                items.append({"item_id": f"I{len(items):06d}", "household_id": hh["household_id"], "name": n,
                              "category": cat, "storage": storage, "purchase_date": pd_.isoformat(),
                              "opened": int(opened), "open_delay": open_delay, "month": pd_.month,
                              "baseline_days": baseline_total_days(cat, storage, opened),
                              "true_days": round(true_total, 2), "price_krw": price[n], "_day": day})
            if online:
                orders.append({"order_id": f"O{len(orders):05d}", "household_id": hh["household_id"],
                               "date": pd_.isoformat(), "n_items": len(basket),
                               "total_krw": sum(price[n] for n in basket), "channel": "grocery_platform"})
            day += hh["interval"]
    return items, orders, households


def run(policy: str = "habit", predictor=None, seed: int = 7) -> dict:
    """predictor(item, today) -> 预测剩余天数；urgency_first 策略用它决定先用哪样。"""
    items, orders, households = _purchases(seed)
    rng = random.Random(seed + 1)  # 做饭 / 发现坏掉的随机数，和采购分开
    by_hh: dict[str, list[dict]] = {}
    for it in items:
        it = {**it, "outcome": None, "end_day": None}
        by_hh.setdefault(it["household_id"], []).append(it)
    out = []
    for hh in households:
        stock: list[dict] = []
        queue = sorted(by_hh.get(hh["household_id"], []), key=lambda x: x["_day"])
        for day in range(DAYS + 30):
            while queue and queue[0]["_day"] == day:
                stock.append(queue.pop(0))
            # 1) 坏掉的被发现、扔掉（坏掉当天或第二天）
            for it in list(stock):
                age = day - it["_day"]
                if age >= it["true_days"] + rng.choice((0, 1)):
                    it["outcome"], it["end_day"] = "discarded", day
                    stock.remove(it)
            # 2) 做饭，用掉 1–3 样
            if stock and day < DAYS and rng.random() < hh["cook_prob"]:
                k = min(len(stock), rng.randint(1, 3))
                if policy == "urgency_first":
                    today = START + timedelta(days=day)
                    chosen = sorted(stock, key=lambda x: predictor(x, today))[:k]
                else:
                    chosen = rng.sample(stock, k)
                for it in chosen:
                    it["outcome"], it["end_day"] = "used", day
                    stock.remove(it)
        for it in stock:  # 模拟结束还在冰箱里的（不计入）
            it["outcome"], it["end_day"] = "in_stock", None
        out += by_hh.get(hh["household_id"], [])
    return {"items": out, "orders": orders, "households": households}


def waste_summary(items: list[dict]) -> dict:
    done = [i for i in items if i["outcome"] in ("used", "discarded")]
    wasted = [i for i in done if i["outcome"] == "discarded"]
    months = DAYS / 30
    return {
        "items": len(done),
        "discard_rate": round(len(wasted) / len(done), 3),
        "wasted_krw_per_household_month": round(sum(i["price_krw"] for i in wasted) / 80 / months),
    }
