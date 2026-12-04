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
