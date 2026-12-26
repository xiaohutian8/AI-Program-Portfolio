"""食材目录：名字 → 类别、过敏原。数字和事实都查表，不问 LLM。"""

import csv
from functools import lru_cache
from pathlib import Path

DATA = Path(__file__).resolve().parents[2] / "data"


@lru_cache
def ingredients() -> dict[str, dict]:
    out = {}
    with (DATA / "ingredients.csv").open(encoding="utf-8") as f:
        for r in csv.DictReader(f):
            out[r["name"]] = {
                "category": r["category"],
                "allergens": [a for a in r["allergens"].split(";") if a],
            }
    return out


def category_of(name: str) -> str | None:
    info = ingredients().get(name)
    return info["category"] if info else None


def allergens_of(name: str) -> list[str]:
    info = ingredients().get(name)
    return info["allergens"] if info else []


ALIASES = {
    "西红柿": "番茄",
    "马铃薯": "土豆",
    "西蓝花": "西兰花",
    "鲜虾": "虾",
    "虾仁": "虾",
    "鸡胸": "鸡胸肉",
    "鸡脯肉": "鸡胸肉",
    "芝士": "奶酪",
    "优格": "酸奶",
}
ALLERGEN_ALIASES = {
    "鸡蛋": "蛋",
    "鸡蛋白": "蛋",
    "蛋类": "蛋",
    "牛奶": "乳制品",
    "奶制品": "乳制品",
    "奶": "乳制品",
    "乳": "乳制品",
    "虾": "甲壳类",
    "虾蟹": "甲壳类",
    "甲壳动物": "甲壳类",
    "三文鱼": "鱼类",
    "鱼": "鱼类",
    "黄豆": "大豆",
    "豆腐": "大豆",
    "花生酱": "花生",
}


def normalize(name: str) -> str:
    name = name.strip()
    return ALIASES.get(name, name)


def allergen_tags() -> list[str]:
    return sorted({a for info in ingredients().values() for a in info["allergens"]})


def normalize_allergens(values: list[str]) -> list[str]:
    return list(dict.fromkeys(ALLERGEN_ALIASES.get(a.strip(), a.strip()) for a in values))


def conflicts(names, allergens) -> list[str]:
    return sorted({a for n in names for a in allergens_of(n)} & set(allergens))
