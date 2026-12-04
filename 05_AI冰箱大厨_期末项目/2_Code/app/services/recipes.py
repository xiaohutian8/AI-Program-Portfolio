"""C1 第二步：确认后的食材 → 推荐菜（排名由代码算，LLM 只写一句解释）。

得分 = 食材覆盖率 + 每用到一样“快过期”食材加 0.5 分；含用户过敏原的菜直接排除（C4 规则）。
"""
import json
from functools import lru_cache
from pathlib import Path

from app.services import catalog, llm

SOON_DAYS = 2  # 剩余天数 ≤ 2 视为“先用”


@lru_cache
def recipes() -> list[dict]:
    path = Path(__file__).resolve().parents[2] / "data" / "recipes.json"
    return json.loads(path.read_text(encoding="utf-8"))


def recipe_allergens(recipe: dict) -> set[str]:
    return {a for ing in recipe["ingredients"] for a in catalog.allergens_of(ing)}


def rank(available: set[str], use_soon: set[str], user_allergens: set[str], top_n: int = 2):
    scored, excluded = [], []
    for r in recipes():
        if recipe_allergens(r) & user_allergens:
            excluded.append(r["name"])
            continue
        need = set(r["ingredients"])
        have = need & available
        if not have:
            continue
        soon = have & use_soon
        score = len(have) / len(need) + 0.5 * len(soon)
        scored.append({"recipe": r, "have": sorted(have), "soon": sorted(soon), "score": round(score, 2)})
    scored.sort(key=lambda x: (-x["score"], x["recipe"]["name"]))
    return scored[:top_n], excluded


def explain(dish: dict) -> str:
    r = dish["recipe"]
    missing = sorted(set(r["ingredients"]) - set(dish["have"]))
    fallback = (f"用到{('、'.join(dish['soon']) + '（快过期）') if dish['soon'] else '、'.join(dish['have'])}"
                + (f"，还缺{'、'.join(missing)}" if missing else "，食材齐全"))
    text = llm.chat(
        "用一句简体中文（30 字内）向用户说明为什么推荐这道菜。只能使用给出的事实，不要编造数字。",
        f"菜名：{r['name']}；已有：{dish['have']}；快过期：{dish['soon']}；还缺：{missing}",
        max_tokens=80,
    )
    return text.strip() if text else fallback
