"""C2 训练：预测“总可用天数”，并和基线（保质期表）比较 MAE。

只有模型 MAE < 基线 MAE 才把 use_model 设为 true，服务才会用模型（否则继续用基线）。
设计文档写的是 XGBoost；这里用 scikit-learn 的 GradientBoosting（同属梯度提升树），
免去额外安装。想换成 XGBoost 只要改 make_model()。

运行：python train/train_model.py [数据文件，默认 data/sample_items_SYNTHETIC.csv]
"""
import json
import sys
from pathlib import Path

import joblib
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import GradientBoostingRegressor
from sklearn.metrics import mean_absolute_error
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder

ROOT = Path(__file__).resolve().parents[1]
FEATURES = ["category", "storage", "opened", "baseline_days"]


def make_model() -> Pipeline:
    pre = ColumnTransformer(
        [("cat", OneHotEncoder(handle_unknown="ignore"), ["category", "storage"])],
        remainder="passthrough",
    )
    return Pipeline([("pre", pre), ("gb", GradientBoostingRegressor(random_state=0))])


def main(path: Path) -> None:
    df = pd.read_csv(path)
    train, test = train_test_split(df, test_size=0.25, random_state=0)
    model = make_model().fit(train[FEATURES], train["actual_days"])

    test = test.assign(pred=model.predict(test[FEATURES]))
    model_mae = mean_absolute_error(test["actual_days"], test["pred"])
    baseline_mae = mean_absolute_error(test["actual_days"], test["baseline_days"])

    def wape(pred_col: str) -> float:
        # WAPE = Σ|实际-预测| / Σ实际（按比例看误差，课上讲的指标；不会被长保质期的酱料主导）
        return float((test["actual_days"] - test[pred_col]).abs().sum() / test["actual_days"].sum())

    def bias(pred_col: str) -> float:
        # Bias = Σ(预测-实际) / Σ实际：正 = 高估（说还能放，其实已经坏了，危险方向），负 = 低估
        return float((test[pred_col] - test["actual_days"]).sum() / test["actual_days"].sum())

    # 每个类别各自的 MAE：用来给预测结果画误差范围（叶菜和酱料的误差量级完全不同）
    by_cat = {
        cat: round(mean_absolute_error(g["actual_days"], g["pred"]), 2)
        for cat, g in test.groupby("category")
    }
    meta = {
        "data": path.name,
        "synthetic": "SYNTHETIC" in path.name,
        "n_train": len(train),
        "n_test": len(test),
        "model_mae": round(model_mae, 2),
        "baseline_mae": round(baseline_mae, 2),
        "model_wape": round(wape("pred"), 3),
        "baseline_wape": round(wape("baseline_days"), 3),
        "model_bias": round(bias("pred"), 3),
        "baseline_bias": round(bias("baseline_days"), 3),
        "mae_by_category": by_cat,
        "use_model": bool(model_mae < baseline_mae),
    }
    (ROOT / "models").mkdir(exist_ok=True)
    joblib.dump(model, ROOT / "models" / "remaining_days.joblib")
    (ROOT / "models" / "remaining_days.meta.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(meta, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "data" / "sample_items_SYNTHETIC.csv")
