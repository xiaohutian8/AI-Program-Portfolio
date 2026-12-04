"""C2 剩余天数预测：基线（保质期表）+ 模型（GradientBoosting）。

规则（来自设计文档）：只有模型在验证集上的 MAE 小于基线 MAE，才用模型；否则用基线。
预测的“总可用天数”减去“已放天数” = 剩余天数。全部由代码计算。
"""
import csv
import json
from datetime import date
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MODEL_PATH = ROOT / "models" / "remaining_days.joblib"
META_PATH = ROOT / "models" / "remaining_days.meta.json"


@lru_cache
def shelf_table() -> dict[str, dict]:
    out = {}
    with (ROOT / "data" / "shelf_life.csv").open(encoding="utf-8") as f:
        for r in csv.DictReader(f):
            out[r["category"]] = {k: (float(v) if v else None) for k, v in r.items() if k != "category"}
    return out


def baseline_total_days(category: str, storage: str, opened: bool) -> float:
    row = shelf_table().get(category)
    if row is None:
        return 3.0  # 目录里没有的类别：保守地按 3 天
    if opened and storage == "fridge" and row.get("opened_fridge"):
        return row["opened_fridge"]
    return row.get(storage) or row["fridge"]


@lru_cache
def _model():
    if not (MODEL_PATH.exists() and META_PATH.exists()):
        return None, None
    meta = json.loads(META_PATH.read_text(encoding="utf-8"))
    if not meta.get("use_model"):
        return None, meta
    import joblib
    return joblib.load(MODEL_PATH), meta


def features(category: str, storage: str, opened: bool, baseline_days: float) -> dict:
    return {"category": category, "storage": storage, "opened": int(opened), "baseline_days": baseline_days}


def predict(category: str, storage: str, opened: bool, purchase_date: date, today: date) -> dict:
    days_since = (today - purchase_date).days
    base_total = baseline_total_days(category, storage, opened)
    model, meta = _model()
    if model is not None:
        import pandas as pd
        total = float(model.predict(pd.DataFrame([features(category, storage, opened, base_total)]))[0])
        mae = meta.get("mae_by_category", {}).get(category, meta["model_mae"])
        method = "model"
    else:
        total = base_total
        mae = max(1.0, base_total * 0.2)  # 没有模型时：按保质期的 20% 给一个保守范围
        method = "baseline"
    remaining = round(total - days_since, 1)
    return {
        "remaining_days": remaining,
        "low": round(max(0.0, remaining - mae), 1),
        "high": round(remaining + mae, 1),
        "method": method,
        "baseline_days": round(base_total - days_since, 1),
    }
