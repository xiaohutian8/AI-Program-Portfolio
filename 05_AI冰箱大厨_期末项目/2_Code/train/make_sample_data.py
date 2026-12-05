"""生成【合成】数据（老师允许：按我们提出的业务流程生成）。

输出到 data/synthetic/：
  households_SYNTHETIC.csv        家庭设定
  inventory_events_SYNTHETIC.csv  每一样食材：购买 → 开封 → 用完 / 扔掉（库存、消耗、丢弃记录）
  orders_SYNTHETIC.csv            生鲜平台下单记录
  assumptions.json                生成数据时的全部假设（文档第 08 节引用）

模型训练只用“扔掉”的记录：扔掉日 − 购买日 ≈ 真实可放天数（被用掉的食材看不到坏掉的那天）。
运行：python train/make_sample_data.py
"""
import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from train import simulate  # noqa: E402

OUT = ROOT / "data" / "synthetic"


def write(name: str, rows: list[dict], fields: list[str]) -> None:
    with (OUT / name).open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    sim = simulate.run("habit")
    items = [i for i in sim["items"] if i["outcome"] != "in_stock"]
    for i in items:
        i["end_date"] = str(simulate.START + simulate.timedelta(days=i["end_day"]))
        i["days_to_end"] = i["end_day"] - i["_day"]
    write("households_SYNTHETIC.csv", sim["households"], ["household_id", "interval", "cook_prob", "fridge_factor"])
    write("inventory_events_SYNTHETIC.csv", items,
          ["item_id", "household_id", "name", "category", "storage", "purchase_date", "opened", "open_delay", "month",
           "baseline_days", "outcome", "end_date", "days_to_end", "price_krw"])
    write("orders_SYNTHETIC.csv", sim["orders"], ["order_id", "household_id", "date", "n_items", "total_krw", "channel"])
    (OUT / "assumptions.json").write_text(json.dumps(simulate.ASSUMPTIONS, ensure_ascii=False, indent=2), encoding="utf-8")
    s = simulate.waste_summary(items)
    print(f"食材 {len(items)} 件（扔掉 {sum(i['outcome'] == 'discarded' for i in items)} 件，扔掉率 {s['discard_rate']}），"
          f"平台订单 {len(sim['orders'])} 笔 → {OUT}")


if __name__ == "__main__":
    main()
