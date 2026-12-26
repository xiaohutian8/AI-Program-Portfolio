"""C2 剩余天数预测：基线（保质期表）+ XGBoost 模型。

规则（来自设计文档）：只有模型在验证集上的 MAE 小于基线 MAE，才用模型；否则用基线。
预测的“总可用天数”（从购买日算起）减去“已放天数” = 剩余天数。全部由代码计算，不用 LLM。
"""

import csv
import json
import math
from datetime import date
from functools import lru_cache
from pathlib import Path
from pickle import UnpicklingError
from threading import Lock

ROOT = Path(__file__).resolve().parents[2]
_model_lock = Lock()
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


def supported(category: str, storage: str, opened: bool) -> bool:
    # 表中未定义的组合不能静默沿用冷藏值。带壳鸡蛋、已开封鸡蛋分开处理。
    row = shelf_table().get(category, {})
    if not row.get(storage):
        return False
    return not (storage == "pantry" and opened and category in {"sauce", "fruit", "vegetable", "leafy_veg"})


def baseline_total_days(category: str, storage: str, opened: bool) -> float:
    row = shelf_table().get(category)
    if row is None:
        return 3.0  # 目录里没有的类别：保守地按 3 天
    if opened and storage == "fridge" and row.get("opened_fridge"):
        return row["opened_fridge"]
    return row.get(storage) or row["fridge"]


@lru_cache
def _load_model():
    if not (MODEL_PATH.exists() and META_PATH.exists()):
        return None, None
    try:
        meta = json.loads(META_PATH.read_text(encoding="utf-8"))
        if not meta.get("use_model") or meta["model_mae"] >= meta["baseline_mae"]:
            return None, meta
        import joblib

        estimator = joblib.load(MODEL_PATH)
        if "xgb__n_jobs" in estimator.get_params():
            estimator.set_params(xgb__n_jobs=1)
        return estimator, meta
    except (OSError, ImportError, KeyError, ValueError, EOFError, UnpicklingError, AttributeError):
        return None, None


def _model():
    with _model_lock:
        return _load_model()


def reload_model() -> None:
    with _model_lock:
        _load_model.cache_clear()
        _estimate.cache_clear()


@lru_cache(maxsize=2048)
def _estimate(model, category, storage, opened, open_delay, month, base_total):
    # 相同特征复用模型输出，用户、日期和包装信息不进缓存。
    import pandas as pd

    x = pd.DataFrame([features(category, storage, opened, open_delay, month, base_total)])
    return float(model.predict(x[FEATURES])[0])


def features(
    category: str, storage: str, opened: bool, open_delay: int, month: int, baseline_days: float
) -> dict:
    """open_delay：购买后第几天开封（没开封 = -1）；month：购买月份（夏天冰箱开关频繁，坏得快）。"""
    return {
        "category": category,
        "storage": storage,
        "opened": int(opened),
        "open_delay": open_delay,
        "month": month,
        "baseline_days": baseline_days,
    }


def predict(
    category: str,
    storage: str,
    opened: bool,
    purchase_date: date,
    today: date,
    opened_date: date | None = None,
    use_by: date | None = None,
    name: str | None = None,
) -> dict:
    days_since = (today - purchase_date).days
    base_total = baseline_total_days(category, storage, opened)
    open_delay = -1 if not opened else max(0, (opened_date - purchase_date).days) if opened_date else 0
    limit = baseline_total_days(category, storage, False)
    if storage == "fridge" and category in {"raw_meat", "cooked_food"}:
        # 本应用不区分整块肉与绞肉，熟食目录只有米饭。这里是提醒上限，不改变训练数据。
        limit = min(limit, 2 if category == "raw_meat" else 1)
    if opened:
        # 开封后的时限从开封时算，但不得延长原有时限。
        after_open = 2 if category == "egg" else base_total
        limit = min(limit, open_delay + after_open)
    if storage == "fridge":
        # 目录可辨别的具体食材使用更短的参考上限，详见 docs/storage_guide.md。
        limit = min(limit, {"番茄": 2, "黄瓜": 6, "西兰花": 5}.get(name, limit))
        if opened and category == "leafy_veg":
            limit = min(limit, open_delay + 2)
    if use_by:
        limit = min(limit, (use_by - purchase_date).days)
    model, meta = _model()
    if model is not None:
        try:
            total = _estimate(model, category, storage, opened, open_delay, purchase_date.month, base_total)
            mae = meta.get("mae_by_category", {}).get(category, meta["model_mae"])
            if not math.isfinite(total) or not math.isfinite(mae) or mae < 0:
                model = None
            method = "model"
        except (ValueError, TypeError, KeyError, ImportError, RuntimeError):
            model = None
    if model is None:
        total = limit
        mae = max(1.0, base_total * 0.2)  # 没有模型时：按保质期的 20% 给一个保守范围
        method = "baseline"
    total = max(0.0, min(limit, total)) if math.isfinite(total) else limit
    remaining = round(total - days_since, 1) + 0.0
    return {
        "remaining_days": remaining,
        "low": round(remaining - mae, 1),
        "high": round(min(limit - days_since, remaining + mae), 1),
        "method": method,
        "baseline_days": round(limit - days_since, 1),
    }
