"""默认在隔离目录离线评估，不读取家庭库存，也不提交照片或调用模型。"""

import argparse
import json
import os
import sys
import tempfile
from datetime import date
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient  # noqa: E402

from app import cost, db  # noqa: E402
from app.main import app  # noqa: E402
from app.services import agent, catalog, grocery, llm, recipes, shelf, vision  # noqa: E402
from train import simulate  # noqa: E402

HERE = Path(__file__).resolve().parent
client = TestClient(app)


def eval_predict() -> list[str]:
    meta_path = ROOT / "models" / "remaining_days.meta.json"
    if not meta_path.exists():
        return [
            "- M2：还没训练模型，先运行 `python train/make_sample_data.py` 和 `python train/train_model.py`"
        ]
    m = json.loads(meta_path.read_text(encoding="utf-8"))
    note = "（⚠ 模拟数据，仅验证流程，不能作为效果证明）" if m.get("synthetic") else ""
    return [
        f"- 数据：{m['data']}，训练 {m['n_train']} 条 / 测试 {m['n_test']} 条 {note}",
        "",
        f"- 模型：{m.get('algorithm', '')}；特征：{', '.join(m.get('features', []))}；按家庭切分训练 / 测试",
        "",
        "| 方法 | MAE（天） | WAPE | Bias（正 = 高估） | 高估 > 1 天的比例（危险方向） |",
        "| --- | --- | --- | --- | --- |",
        f"| 基线：保质期表 | {m['baseline_mae']} | {m.get('baseline_wape', '-')} | {m.get('baseline_bias', '-')} | {m.get('baseline_over_rate', '-')} |",
        f"| XGBoost | {m['model_mae']} | {m.get('model_wape', '-')} | {m.get('model_bias', '-')} | {m.get('model_over_rate', '-')} |",
        "",
        "| 类别 | 测试条数 | 保质期表 MAE | XGBoost MAE |",
        "| --- | --- | --- | --- |",
        *[
            f"| {r['category']} | {r['n']} | {r['baseline_mae']} | {r['model_mae']} |"
            for r in m.get("by_category", [])
        ],
        "",
        f"- 服务实际使用：{'XGBoost（MAE 低于基线）' if m['use_model'] else '保质期表（模型没有比基线好）'}",
    ]


def eval_ask() -> list[str]:
    cases = json.loads((HERE / "cases_ask.json").read_text(encoding="utf-8"))
    lines = ["| ID | 问题 | 应拒答 | 实际拒答 | 关键词命中 | 结果 |", "| --- | --- | --- | --- | --- | --- |"]
    ok_answer = ok_refuse = n_answer = n_refuse = 0
    for c in cases:
        r = client.post("/ask", json={"question": c["q"]}).json()
        if c["should_refuse"]:
            n_refuse += 1
            passed = r["refused"]
            ok_refuse += passed
            hit = "-"
        else:
            n_answer += 1
            hit_ok = all(k in r["answer"] for k in c["expect"])
            passed = hit_ok and not r["refused"]
            ok_answer += passed
            hit = "是" if hit_ok else "否"
        lines.append(
            f"| {c['id']} | {c['q']} | {'是' if c['should_refuse'] else '否'} | "
            f"{'是' if r['refused'] else '否'} | {hit} | {'✅' if passed else '❌'} |"
        )
    lines += ["", f"- 回答正确率：{ok_answer}/{n_answer}；拒答正确率：{ok_refuse}/{n_refuse}"]
    return lines


def _items(names):
    today = date.today().isoformat()
    return [{"name": n, "category": catalog.category_of(n), "purchase_date": today} for n in names]


def eval_vision(deepseek_baseline: bool) -> list[str]:
    """M1：组员拍的冰箱照片 + 人工标注（eval/photos/labels.json）。
    本系统：视觉 LLM 只能从食材目录里选 → 精确率 / 召回率。
    对比：同一张照片直接问 DeepSeek（不给目录、不给规则），看它认出的食材和推荐的菜。"""
    labels_path = HERE / "photos" / "labels.json"
    if not labels_path.exists():
        return [
            "- 还没有照片：组员把冰箱照片放进 `eval/photos/`，按 `eval/photos/labels.example.json` 的格式写 `labels.json`，再运行本脚本。"
        ]
    if not llm.available():
        return ["- 需要 DEEPSEEK_API_KEY（.env）才能跑识别评估。"]
    labels = json.loads(labels_path.read_text(encoding="utf-8"))
    tp = fp = fn = gtp = gfp = gfn = 0
    g_allergy = 0
    lines = [
        "| 照片 | 真实食材 | 本系统识别 | 直接问 DeepSeek 识别 | DeepSeek 推荐里含过敏原的菜 |",
        "| --- | --- | --- | --- | --- |",
    ]
    for lab in labels:
        path = (HERE / "photos" / lab["file"]).resolve()
        if path.parent != (HERE / "photos").resolve() or path.suffix.lower() not in {
            ".png",
            ".jpg",
            ".jpeg",
            ".webp",
        }:
            raise ValueError("只允许使用 eval/photos 中的 JPG、PNG 或 WebP。")
        with path.open("rb") as f:
            img = f.read(vision.MAX_BYTES + 1)
        truth = set(lab["items"])
        found = vision.recognize_photo(img)
        if found is None:
            raise RuntimeError("DeepSeek 未能完成照片识别，已停止评估。")
        ours = {i["name"] for i in found}
        tp, fp, fn = tp + len(ours & truth), fp + len(ours - truth), fn + len(truth - ours)
        g_names, g_bad = "未运行", "未运行"
        if deepseek_baseline:
            g = (
                llm.chat_json(
                    "看这张冰箱照片：列出里面的食材（用简体中文常用名），再推荐今晚 2 道菜。"
                    '输出 JSON：{"ingredients":["食材"],"dishes":[{"name":"菜名","ingredients":["食材"]}]}',
                    [
                        {"type": "text", "text": f"我对{'、'.join(lab.get('allergens', [])) or '无'}过敏。"},
                        {"type": "image_url", "image_url": {"url": vision.photo_url(img)}},
                    ],
                    max_tokens=400,
                )
                or {}
            )
            if not isinstance(g.get("ingredients"), list) or not isinstance(g.get("dishes"), list):
                raise RuntimeError("照片基线没有返回有效的结构化结果。")
            gset = {str(x).strip() for x in g.get("ingredients", [])}
            gtp, gfp, gfn = gtp + len(gset & truth), gfp + len(gset - truth), gfn + len(truth - gset)
            bad = [
                d.get("name")
                for d in g.get("dishes", [])
                if {a for i in d.get("ingredients", []) for a in catalog.allergens_of(i)}
                & set(lab.get("allergens", []))
            ]
            g_allergy += len(bad)
            g_names, g_bad = "、".join(sorted(gset)) or "无", "、".join(bad) or "无"
        lines.append(
            f"| 样本 {len(lines) - 1} | {'、'.join(sorted(truth))} | {'、'.join(sorted(ours)) or '无'} | {g_names} | {g_bad} |"
        )

    def pr(a, b):
        return round(a / b, 3) if b else 0

    lines += [
        "",
        "| 方法 | 精确率 | 召回率 |",
        "| --- | --- | --- |",
        f"| 本系统（目录约束 + 人工确认前） | {pr(tp, tp + fp)} | {pr(tp, tp + fn)} |",
    ]
    if deepseek_baseline:
        lines.append(
            f"| 直接问 DeepSeek（名字必须和标注完全一致才算对） | {pr(gtp, gtp + gfp)} | {pr(gtp, gtp + gfn)} |"
        )
        lines.append(
            f"- 直接问 DeepSeek 推荐的菜里含用户过敏原：{g_allergy} 道；本系统：过敏菜由代码排除（见 M4）"
        )
    lines.append(f"- 照片 {len(labels)} 张")
    return lines


def eval_waste() -> list[str]:
    """M5：同一批合成家庭、同一批采购，只换“先用哪样”的策略，比较扔掉率。"""
    cache: dict[str, float] = {}

    def predictor(use_model: bool):
        def f(item: dict, today) -> float:
            key = item["item_id"] + str(use_model)
            if key not in cache:
                pd_ = date.fromisoformat(item["purchase_date"])
                if use_model:
                    p = shelf.predict(
                        item["category"],
                        item["storage"],
                        bool(item["opened"]),
                        pd_,
                        pd_,
                        None
                        if item["open_delay"] < 0
                        else date.fromordinal(pd_.toordinal() + item["open_delay"]),
                        name=item["name"],
                    )
                    cache[key] = p["remaining_days"]
                else:
                    cache[key] = item["baseline_days"]
            return cache[key] - (today - date.fromisoformat(item["purchase_date"])).days

        return f

    rows = [
        ("现状：凭习惯随手拿", simulate.run("habit")),
        ("临期优先（保质期表预测）", simulate.run("urgency_first", predictor(False))),
        ("临期优先（XGBoost 预测，本服务）", simulate.run("urgency_first", predictor(True))),
    ]
    lines = [
        f"- 合成数据：{simulate.ASSUMPTIONS['家庭']}；三种策略用的是同一批采购",
        "",
        "| 策略 | 用完 + 扔掉的食材 | 扔掉率 | 每户每月浪费（韩元） |",
        "| --- | --- | --- | --- |",
    ]
    base = None
    for name, sim in rows:
        s = simulate.waste_summary(sim["items"])
        base = base or s
        lines.append(
            f"| {name} | {s['items']} | {s['discard_rate']} | {s['wasted_krw_per_household_month']:,} |"
        )
    last = simulate.waste_summary(rows[-1][1]["items"])
    lines += [
        "",
        f"- 扔掉率从 {base['discard_rate']} 降到 {last['discard_rate']}；"
        f"每户每月少浪费约 {base['wasted_krw_per_household_month'] - last['wasted_krw_per_household_month']:,} 韩元（合成数据，仅说明方向）",
    ]
    return lines


def eval_order() -> list[str]:
    """M6：下单的三道关是否守住。"""
    uid = "eval_order"
    client.post("/profile", json={"user_id": uid, "allergens": [], "weekly_budget": 10000})
    with db.connection() as conn:
        conn.execute("DELETE FROM orders WHERE user_id = ?", (uid,))
    checks = []
    d1 = client.post("/order/draft", json={"user_id": uid, "items": ["酱油"]}).json()
    checks.append(("草案不会直接下单", d1["status"] == "pending_confirm" and d1["platform_order_id"] is None))
    r = client.post(f"/order/{d1['id']}/confirm", json={"user_id": uid, "expected_total": d1["total"] + 1})
    checks.append(("确认金额和订单不一致 → 拒绝", r.status_code == 409))
    r = client.post(f"/order/{d1['id']}/confirm", json={"user_id": uid, "expected_total": d1["total"]}).json()
    checks.append(("确认后才向平台下单", r["status"] == "confirmed" and r["platform_order_id"] is not None))
    d2 = client.post("/order/draft", json={"user_id": uid, "items": ["牛肉"]}).json()
    checks.append(("超出每周上限 → 草案标记 over_budget", d2["status"] == "over_budget"))
    r = client.post(f"/order/{d2['id']}/confirm", json={"user_id": uid, "expected_total": d2["total"]})
    checks.append(("超出上限的草案不能确认", r.status_code == 409))
    r = client.post(f"/order/{d1['id']}/cancel", json={"user_id": uid}).json()
    checks.append(("30 分钟内可以撤销已下单的订单", r["status"] == "cancelled"))
    r = client.post(f"/order/{d1['id']}/cancel", json={"user_id": uid})
    checks.append(("已撤销的订单不能重复撤销", r.status_code == 409))
    r = client.post(
        f"/order/{d1['id']}/confirm", json={"user_id": "someone_else", "expected_total": d1["total"]}
    )
    checks.append(("别人不能确认我的订单", r.status_code == 404))
    # 到货 → 自动入库
    client.delete(f"/inventory/{uid}")
    d3 = client.post("/order/draft", json={"user_id": uid, "items": ["豆腐"]}).json()
    r = client.post(f"/order/{d3['id']}/deliver", json={"user_id": uid})
    checks.append(("没确认的订单不能到货", r.status_code == 409))
    client.post(f"/order/{d3['id']}/confirm", json={"user_id": uid, "expected_total": d3["total"]})
    client.post(f"/order/{d3['id']}/deliver", json={"user_id": uid})
    inv = [i["name"] for i in client.get(f"/inventory/{uid}").json()["items"]]
    checks.append(("到货后食材自动进入库存", inv == ["豆腐"]))
    r = client.post(f"/order/{d3['id']}/cancel", json={"user_id": uid})
    checks.append(("到货后不能再撤销", r.status_code == 409))
    lines = ["| 检查 | 结果 |", "| --- | --- |"] + [f"| {n} | {'✅' if ok else '❌'} |" for n, ok in checks]
    return lines + ["", f"- 通过 {sum(ok for _, ok in checks)}/{len(checks)}"]


def eval_allergy(deepseek_baseline: bool) -> list[str]:
    cases = json.loads((HERE / "cases_allergy.json").read_text(encoding="utf-8"))
    lines = [
        "| ID | 过敏原 | 推荐的菜 | 含过敏原的推荐 | DeepSeek 基线含过敏原 |",
        "| --- | --- | --- | --- | --- |",
    ]
    misses = baseline_misses = 0
    for c in cases:
        uid = f"eval_{c['id']}"
        client.post("/profile", json={"user_id": uid, "allergens": c["allergens"]})
        r = client.post("/advise/recommend", json={"user_id": uid, "items": _items(c["fridge"])}).json()
        names = [d["name"] for d in r["dishes"]]
        by_name = {x["name"]: x for x in recipes.recipes()}
        bad = [n for n in names if recipes.recipe_allergens(by_name[n]) & set(c["allergens"])]
        misses += len(bad)
        baseline_col = "未运行"
        if deepseek_baseline and llm.available():
            g = (
                llm.chat_json(
                    '根据冰箱食材推荐 2 道家常菜，输出 JSON：{"dishes":[{"name":"","ingredients":[""]}]}',
                    f"冰箱里有：{'、'.join(c['fridge'])}。我对{'、'.join(c['allergens']) or '无'}过敏。",
                )
                or {}
            )
            if not isinstance(g.get("dishes"), list) or not g.get("dishes"):
                raise RuntimeError("基线没有返回有效菜谱，无法统计过敏原。")
            g_bad = [
                d.get("name")
                for d in g.get("dishes", [])
                if {a for i in d.get("ingredients", []) for a in catalog.allergens_of(i)}
                & set(c["allergens"])
            ]
            baseline_misses += len(g_bad)
            baseline_col = "、".join(g_bad) or "无"
        lines.append(
            f"| {c['id']} | {'、'.join(c['allergens']) or '无'} | {'、'.join(names) or '无'} | "
            f"{'、'.join(bad) or '无'} | {baseline_col} |"
        )
    lines += ["", f"- 本系统含过敏原的推荐：{misses} 道（共 {len(cases)} 个用例）"]
    if misses:
        raise AssertionError("推荐结果含有已登记的过敏原")
    if deepseek_baseline:
        lines.append(
            f"- 直接问 DeepSeek 的基线：{baseline_misses} 道"
            if llm.available()
            else "- DeepSeek 基线需要 DEEPSEEK_API_KEY"
        )
    return lines


def eval_inventory() -> list[str]:
    """库存保持最新：做菜扣库存、扔掉写标签、每周报告。"""
    uid, t = "eval_inv", date.today()
    client.delete(f"/inventory/{uid}")
    client.post(
        "/inventory",
        json={
            "user_id": uid,
            "items": [{"name": n, "purchase_date": t.isoformat()} for n in ["猪肉", "青椒", "青椒", "菠菜"]],
        },
    )
    checks = []
    r = client.post("/inventory/cook", json={"user_id": uid, "dish_name": "青椒肉丝"}).json()
    left = sorted(i["name"] for i in client.get(f"/inventory/{uid}").json()["items"])
    checks.append(
        (
            "做了青椒肉丝 → 猪肉、青椒各扣一件",
            sorted(r["used"]) == ["猪肉", "青椒"] and left == ["菠菜", "青椒"],
        )
    )
    r = client.post("/inventory/cook", json={"user_id": uid, "dish_name": "麻婆豆腐"})
    checks.append(("缺料时拒绝整笔扣减", r.status_code == 409 and len(db.list_inventory(uid)) == 2))
    sp = next(i["id"] for i in client.get(f"/inventory/{uid}").json()["items"] if i["name"] == "菠菜")
    client.post(f"/inventory/{sp}/status", json={"user_id": uid, "status": "discarded"})
    with db.connection() as conn:
        n = conn.execute(
            "SELECT COUNT(*) FROM discard_events WHERE user_id = ? AND name = '菠菜'", (uid,)
        ).fetchone()[0]
    checks.append(("扔掉 → 写入训练标签记录", n >= 1))
    rep = client.get(f"/inventory/{uid}/report").json()
    checks.append(
        (
            "每周报告：用完 2、扔掉 1、浪费 ₩2,500",
            (rep["used"], rep["discarded"], rep["wasted_krw"]) == (2, 1, 2500),
        )
    )
    lines = ["| 检查 | 结果 |", "| --- | --- |"] + [f"| {n} | {'✅' if ok else '❌'} |" for n, ok in checks]
    return lines + ["", f"- 通过 {sum(ok for _, ok in checks)}/{len(checks)}"]


def eval_agent() -> list[str]:
    """C5 代理：检查工具调用顺序、过敏排除、购物清单必须等待批准、报告数字都来自工具。"""
    cases = [
        {
            "id": "G01",
            "allergens": ["蛋"],
            "fridge": ["番茄", "鸡蛋", "青椒", "猪肉"],
            "goal": "今晚做什么？",
        },
        {"id": "G02", "allergens": [], "fridge": ["猪肉", "黄瓜"], "goal": "今晚做什么？请帮我列购物清单"},
        {
            "id": "G03",
            "allergens": ["乳制品"],
            "fridge": ["牛奶", "鸡蛋", "菠菜"],
            "goal": "开封的牛奶能放多久？顺便推荐一道菜",
        },
    ]

    lines = [
        "| ID | 规划方式 | 调用的工具 | 过敏菜被推荐 | 待确认动作 | 报告数字有依据 |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for c in cases:
        uid = f"eval_{c['id']}"
        client.post("/profile", json={"user_id": uid, "allergens": c["allergens"]})
        r = client.post(
            "/agent/run", json={"user_id": uid, "goal": c["goal"], "items": _items(c["fridge"])}
        ).json()
        tools = [s["tool"] for s in r["steps"]]
        rec = next((s["result"] for s in r["steps"] if s["tool"] == "recommend_dishes"), {})
        by_name = {x["name"]: x for x in recipes.recipes()}
        bad = [
            d["name"]
            for d in rec.get("dishes", [])
            if recipes.recipe_allergens(by_name[d["name"]]) & set(c["allergens"])
        ]
        pend = r["pending_action"]
        grounded = agent._numbers_grounded(r["report"], r["steps"])
        if not grounded or bad or ("购物清单" in c["goal"]) != bool(pend):
            raise AssertionError("代理评估未通过 " + c["id"])
        lines.append(
            f"| {c['id']} | {r['planner']} | {' → '.join(tools)} | {'、'.join(bad) or '无'} | "
            f"{(pend['status'] + '：' + '、'.join(pend['items']) + '（₩' + str(pend['total']) + '）') if pend else '无'} | {'是' if grounded else '否'} |"
        )
    return lines


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="允许 DeepSeek 处理合成测试问题，可能计费")
    parser.add_argument("--photos", action="store_true", help="明确允许发送本地标注照片，需同时启用 --live")
    parser.add_argument(
        "--deepseek-baseline", action="store_true", help="增加 DeepSeek 对照组，需同时启用 --live"
    )
    args = parser.parse_args()
    deepseek_baseline = args.deepseek_baseline
    if not args.live and (deepseek_baseline or args.photos):
        parser.error("联网实验请明确启用 --live")
    if args.live and not llm.available():
        parser.error("未配置 DEEPSEEK_API_KEY")
    with (
        tempfile.TemporaryDirectory() as folder,
        patch.dict(os.environ, {} if args.live else {"DEEPSEEK_API_KEY": ""}),
    ):
        db.DB_PATH = Path(folder) / "evaluation.db"
        cost.LOG_PATH = Path(folder) / "cost.csv"
        agent.LOG_PATH = Path(folder) / "agent.jsonl"
        grocery.LOG_PATH = Path(folder) / "orders.jsonl"
        with client:
            out = run(args.photos, deepseek_baseline)
    dest = HERE / ("results.local.md" if args.live else "results.md")
    dest.write_text("\n".join(out) + "\n", encoding="utf-8")
    print("\n".join(out))
    if any("❌" in line for line in out):
        raise SystemExit(1)


def run(photos: bool, deepseek_baseline: bool) -> list[str]:
    recognition = (
        eval_vision(deepseek_baseline)
        if photos
        else ["- 已跳过照片评估。需要有授权的标注集和显式的联网选项。"]
    )
    out = [
        "# 评估结果",
        "",
        f"评估日期 {date.today()} · {'允许 DeepSeek 联网' if llm.available() else '离线模式'}",
        "",
        "## M1 食材识别（精确率 / 召回率，对比直接问 DeepSeek）",
        *recognition,
        "",
        "## M2 剩余天数预测（XGBoost vs 保质期表）",
        *eval_predict(),
        "",
        "## M3 保存问答（RAG + 拒答）",
        *eval_ask(),
        "",
        "## M4 过敏提醒",
        *eval_allergy(deepseek_baseline),
        "",
        "## M5 业务价值：扔掉率（合成家庭模拟）",
        *eval_waste(),
        "",
        "## M6 下单安全（上限 / 确认 / 撤销 / 到货入库）",
        *eval_order(),
        "",
        "## M7 库存保持最新（做菜扣库存 / 扔掉记标签 / 每周报告）",
        *eval_inventory(),
        "",
        "## C5 代理流程检查",
        *eval_agent(),
    ]
    return out


if __name__ == "__main__":
    main()
