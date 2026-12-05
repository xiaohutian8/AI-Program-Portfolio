"""C2 训练：XGBoost 预测“总可用天数”，用 MAE 和保质期表基线比较。

数据：data/synthetic/inventory_events_SYNTHETIC.csv 里 outcome = discarded 的记录
      标签 y = 扔掉日 − 购买日（days_to_end）
切分：按家庭切分（同一家庭不会同时出现在训练集和测试集），避免数据泄漏。
只有模型 MAE < 基线 MAE 才把 use_model 设为 true，服务才会用模型（否则继续用基线）。

运行：python train/train_model.py [数据文件]
"""
import json
import sys
from pathlib import Path

import joblib
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.metrics import mean_absolute_error
from sklearn.model_selection import GroupShuffleSplit
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder
from xgboost import XGBRegressor

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app.services.shelf import FEATURES  # noqa: E402

DEFAULT_DATA = ROOT / "data" / "synthetic" / "inventory_events_SYNTHETIC.csv"


def make_model() -> Pipeline:
    pre = ColumnTransformer(
        [("cat", OneHotEncoder(handle_unknown="ignore"), ["category", "storage"])],
        remainder="passthrough",
    )
    # 预测 40% 分位数而不是中位数：故意略偏保守。高估（说还能放、其实已坏）比低估危险，
    # 对比实验：中位数 MAE 0.757 / 高估率 21%；0.4 分位 MAE 0.751 / 高估率 8.6%（合成数据）
    xgb = XGBRegressor(n_estimators=300, max_depth=4, learning_rate=0.05, subsample=0.9,
                       objective="reg:quantileerror", quantile_alpha=0.4, random_state=0)
    return Pipeline([("pre", pre), ("xgb", xgb)])


def main(path: Path) -> None:
    df = pd.read_csv(path)
    df = df[df["outcome"] == "discarded"].rename(columns={"days_to_end": "actual_days"})
    split = GroupShuffleSplit(n_splits=1, test_size=0.25, random_state=0)
    tr_idx, te_idx = next(split.split(df, groups=df["household_id"]))
    train, test = df.iloc[tr_idx], df.iloc[te_idx]
    model = make_model().fit(train[FEATURES], train["actual_days"])

    test = test.assign(pred=model.predict(test[FEATURES]))
    model_mae = mean_absolute_error(test["actual_days"], test["pred"])
    baseline_mae = mean_absolute_error(test["actual_days"], test["baseline_days"])

    def wape(col: str) -> float:  # Σ|实际-预测| / Σ实际
        return float((test["actual_days"] - test[col]).abs().sum() / test["actual_days"].sum())

    def bias(col: str) -> float:  # 正 = 高估（说还能放，其实已经坏了，危险方向）
        return float((test[col] - test["actual_days"]).sum() / test["actual_days"].sum())

    def over_rate(col: str) -> float:  # 高估超过 1 天的比例
        return float(((test[col] - test["actual_days"]) > 1).mean())

    by_cat = {}
    for cat, g in test.groupby("category"):
        by_cat[cat] = round(mean_absolute_error(g["actual_days"], g["pred"]), 2)
    by_cat_table = [
        {"category": cat, "n": len(g), "baseline_mae": round(mean_absolute_error(g["actual_days"], g["baseline_days"]), 2),
         "model_mae": round(mean_absolute_error(g["actual_days"], g["pred"]), 2)}
        for cat, g in test.groupby("category")
    ]
    meta = {
        "data": path.name,
        "synthetic": "SYNTHETIC" in path.name,
        "algorithm": "XGBoost (XGBRegressor, 0.4 分位数回归)",
        "features": FEATURES,
        "n_train": len(train),
        "n_test": len(test),
        "model_mae": round(model_mae, 2),
        "baseline_mae": round(baseline_mae, 2),
        "model_wape": round(wape("pred"), 3),
        "baseline_wape": round(wape("baseline_days"), 3),
        "model_bias": round(bias("pred"), 3),
        "baseline_bias": round(bias("baseline_days"), 3),
        "model_over_rate": round(over_rate("pred"), 3),
        "baseline_over_rate": round(over_rate("baseline_days"), 3),
        "mae_by_category": by_cat,
        "by_category": by_cat_table,
        "use_model": bool(model_mae < baseline_mae),
    }
    (ROOT / "models").mkdir(exist_ok=True)
    joblib.dump(model, ROOT / "models" / "remaining_days.joblib")
    (ROOT / "models" / "remaining_days.meta.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in meta.items() if k not in ("by_category", "mae_by_category")},
                     ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_DATA)
