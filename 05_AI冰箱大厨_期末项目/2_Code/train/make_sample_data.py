"""生成【模拟】训练数据，只用来跑通训练流程。

⚠ 这里的“真实可用天数”是按假设规则随机生成的，不是真实数据，
   不能拿它的评估结果当作期末报告里的效果证明。
   真实数据来源：用户在 App 里点“扔掉了”时写入 discard_events 表（见 app/db.py），
   或者组员自己记录 2–3 周的冰箱食材（购买日、开封与否、哪天坏掉/扔掉）。

运行：python train/make_sample_data.py
"""
import csv
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app.services.shelf import baseline_total_days, shelf_table  # noqa: E402

# 假设：不同类别实际比表格坏得快/慢（模型应该能学到这种系统性偏差）
ASSUMED_FACTOR = {"leafy_veg": 0.7, "raw_seafood": 0.8, "tofu": 0.85, "cheese": 1.2, "egg": 1.1, "sauce": 1.0}

random.seed(42)
rows = []
for category in shelf_table():
    for storage in ("fridge", "freezer", "pantry"):
        if not shelf_table()[category].get(storage):
            continue
        for opened in (False, True):
            for _ in range(25):
                base = baseline_total_days(category, storage, opened)
                factor = ASSUMED_FACTOR.get(category, 0.95) * (0.9 if opened else 1.0)
                actual = max(0.5, random.gauss(base * factor, base * 0.12))
                rows.append({"category": category, "storage": storage, "opened": int(opened),
                             "baseline_days": base, "actual_days": round(actual, 1)})

out = ROOT / "data" / "sample_items_SYNTHETIC.csv"
with out.open("w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=rows[0].keys())
    w.writeheader()
    w.writerows(rows)
print(f"写入 {len(rows)} 条模拟数据 → {out}")
