"""C1 推荐：排序、过滤和解释共用同一组事实，无需额外调用模型。

评分规则（按利益相关者价值设计，权重写死在代码里、可审计）：
  得分 = 2.0 × 临期度 + 1.0 × 覆盖率 − 0.3 × 缺几样
  临期度 = Σ 1 / (1 + 剩余天数)    ← 剩 0 天 = 1 分，剩 1 天 = 0.5，剩 3 天 = 0.25，剩 7 天 = 0.125
  覆盖率 = 已有食材 / 菜需要的食材  ← 少买东西
  缺几样 = 还要买几样              ← 缺的可以去生鲜平台下单，但不让“多买”压过“少浪费”
- 用户价值（少扔、省钱）权重最高：临期度 × 2，所以快坏的食材一定优先被用掉。
- 含用户过敏原的菜：代码查食材目录直接排除，不交给 LLM。
- 已过期的食材（剩余 < 0）不参与推荐。
"""

import json
from functools import lru_cache
from pathlib import Path

from app.services import catalog

SOON_DAYS = 2  # 剩余天数 ≤ 2 视为“临期，先用”
W_URGENCY, W_COVERAGE, W_MISSING = 2.0, 1.0, 0.3


@lru_cache
def recipes() -> list[dict]:
    path = Path(__file__).resolve().parents[2] / "data" / "recipes.json"
    steps = json.loads(path.with_name("cookbook.json").read_text(encoding="utf-8"))
    return [{**r, "steps": steps[r["name"]]} for r in json.loads(path.read_text(encoding="utf-8"))]


def recipe_allergens(recipe: dict) -> set[str]:
    return {a for ing in recipe["ingredients"] for a in catalog.allergens_of(ing)}


def urgency(days: float) -> float:
    return 1.0 / (1.0 + max(days, 0.0))


def find(name: str) -> dict | None:
    return next((r for r in recipes() if r["name"] == name), None)


def rank(remaining: dict[str, float], user_allergens: set[str], top_n: int = 2, on_hand_only: bool = False):
    """remaining：食材 → 剩余天数（只传未过期的）。返回 (前 top_n 道菜, 因过敏排除的菜名)。"""
    scored, excluded = [], []
    available = {name for name, days in remaining.items() if days >= 0}
    if user_allergens.difference(catalog.allergen_tags()):
        return [], [r["name"] for r in recipes()]
    for r in recipes():
        if recipe_allergens(r) & user_allergens:
            excluded.append(r["name"])
            continue
        need = set(r["ingredients"])
        have = need & available
        if not have or (on_hand_only and need - have):
            continue
        u = sum(urgency(remaining[n]) for n in sorted(have))
        cov = len(have) / len(need)
        miss = len(need - have)
        score = W_URGENCY * u + W_COVERAGE * cov - W_MISSING * miss
        scored.append(
            {
                "recipe": r,
                "have": sorted(have, key=lambda n: (remaining[n], n)),
                "soon": sorted(
                    (n for n in have if remaining[n] <= SOON_DAYS), key=lambda n: (remaining[n], n)
                ),
                "missing": sorted(need - have),
                "score": round(score, 2),
                "detail": {"urgency": round(u, 2), "coverage": round(cov, 2), "missing": miss},
            }
        )
    scored.sort(key=lambda x: (-x["score"], x["recipe"]["name"]))
    return scored[:top_n], excluded


def explain(dish: dict, remaining: dict[str, float]) -> str:
    if dish["soon"]:
        first = "、".join(f"{n}（约 {remaining[n]:g} 天）" for n in dish["soon"])
        return f"优先用掉临近估算期限的{first}。"
    if not dish["missing"]:
        return "主料已齐，可以直接用现有库存做这道菜。"
    return f"已有{len(dish['have'])}样主料，补齐{len(dish['missing'])}样就能做。"
