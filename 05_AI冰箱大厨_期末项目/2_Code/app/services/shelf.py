"""C2 剩余天数预测：基线（保质期表）+ XGBoost 模型。

规则（来自设计文档）：只有模型在验证集上的 MAE 小于基线 MAE，才用模型；否则用基线。
预测的“总可用天数”（从购买日算起）减去“已放天数” = 剩余天数。全部由代码计算，不用 LLM。
"""
import csv
import json
from datetime import date
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MODEL_PATH = ROOT / "models" / "remaining_days.joblib"
META_PATH = ROOT / "models" / "remaining_days.meta.json"
FEATURES = ["category", "storage", "opened", "open_delay", "month", "baseline_days"]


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


def reload_model() -> None:
    _model.cache_clear()


def features(category: str, storage: str, opened: bool, open_delay: int, month: int, baseline_days: float) -> dict:
    """open_delay：购买后第几天开封（没开封 = -1）；month：购买月份（夏天冰箱开关频繁，坏得快）。"""
    return {"category": category, "storage": storage, "opened": int(opened), "open_delay": open_delay,
            "month": month, "baseline_days": baseline_days}


def predict(category: str, storage: str, opened: bool, purchase_date: date, today: date,
            opened_date: date | None = None) -> dict:
    days_since = (today - purchase_date).days
    base_total = baseline_total_days(category, storage, opened)
    open_delay = -1 if not opened else max(0, (opened_date - purchase_date).days) if opened_date else 0
    model, meta = _model()
    if model is not None:
        import pandas as pd
        x = pd.DataFrame([features(category, storage, opened, open_delay, purchase_date.month, base_total)])
        total = float(model.predict(x[FEATURES])[0])
        mae = meta.get("mae_by_category", {}).get(category, meta["model_mae"])
        method = "model"
    else:
        total = base_total
        mae = max(1.0, base_total * 0.2)  # 没有模型时：按保质期的 20% 给一个保守范围
        method = "baseline"
    remaining = round(total - days_since, 1) + 0.0  # + 0.0 去掉 -0.0
    return {
        "remaining_days": remaining,
        "low": round(max(0.0, remaining - mae), 1),
        "high": round(remaining + mae, 1),
        "method": method,
        "baseline_days": round(base_total - days_since, 1),
    }
