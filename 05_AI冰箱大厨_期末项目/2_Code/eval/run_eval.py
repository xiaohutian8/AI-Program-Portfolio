"""评估脚本：跑测试用例、和基线比较，结果写到 eval/results.md（直接贴进项目文档）。

  M1 食材识别：精确率 / 召回率；同一张照片直接问 GPT 的对比（需要 eval/photos/ 和 API Key）
  M2 剩余天数：XGBoost MAE vs 保质期表 MAE（来自 models/remaining_days.meta.json）
  M3 保存问答：关键词正确率、拒答正确率（12 个用例）
  M4 过敏提醒：推荐结果里漏掉的过敏菜数（应为 0）；--gpt-baseline 时同样用例直接问 GPT
  M5 业务价值：同一批合成家庭，现状（随手拿）vs 用我们的临期优先推荐 → 扔掉率、每月浪费金额
  M6 下单安全：消费上限、确认金额、撤销的规则测试
  C5 代理：工具调用、过敏排除、下单必须确认、报告数字有依据

运行：python eval/run_eval.py [--gpt-baseline]
"""
import json
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402
from app.services import catalog, llm, recipes, shelf, vision  # noqa: E402
from train import simulate  # noqa: E402

HERE = Path(__file__).resolve().parent
client = TestClient(app)


def eval_predict() -> list[str]:
    meta_path = ROOT / "models" / "remaining_days.meta.json"
    if not meta_path.exists():
        return ["- M2：还没训练模型，先运行 `python train/make_sample_data.py` 和 `python train/train_model.py`"]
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
        *[f"| {r['category']} | {r['n']} | {r['baseline_mae']} | {r['model_mae']} |" for r in m.get("by_category", [])],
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
        lines.append(f"| {c['id']} | {c['q']} | {'是' if c['should_refuse'] else '否'} | "
                     f"{'是' if r['refused'] else '否'} | {hit} | {'✅' if passed else '❌'} |")
    lines += ["", f"- 回答正确率：{ok_answer}/{n_answer}；拒答正确率：{ok_refuse}/{n_refuse}"]
    return lines


def _items(names):
    today = date.today().isoformat()
    return [{"name": n, "category": catalog.category_of(n), "purchase_date": today} for n in names]


def eval_vision(gpt_baseline: bool) -> list[str]:
    """M1：组员拍的冰箱照片 + 人工标注（eval/photos/labels.json）。
    本系统：视觉 LLM 只能从食材目录里选 → 精确率 / 召回率。
    对比：同一张照片直接问 GPT（不给目录、不给规则），看它认出的食材和推荐的菜。"""
    labels_path = HERE / "photos" / "labels.json"
    if not labels_path.exists():
        return ["- 还没有照片：组员把冰箱照片放进 `eval/photos/`，按 `eval/photos/labels.example.json` 的格式写 `labels.json`，再运行本脚本。"]
    if not llm.available():
        return ["- 需要 OPENAI_API_KEY（.env）才能跑识别评估。"]
    labels = json.loads(labels_path.read_text(encoding="utf-8"))
    tp = fp = fn = gtp = gfp = gfn = 0
    g_allergy = s_allergy = 0
    lines = ["| 照片 | 真实食材 | 本系统识别 | 直接问 GPT 识别 | GPT 推荐里含过敏原的菜 |", "| --- | --- | --- | --- | --- |"]
    for lab in labels:
        img = (HERE / "photos" / lab["file"]).read_bytes()
        mime = "image/png" if lab["file"].lower().endswith(".png") else "image/jpeg"
        truth = set(lab["items"])
        ours = {i["name"] for i in (vision.recognize_photo(img, mime) or [])}
        tp, fp, fn = tp + len(ours & truth), fp + len(ours - truth), fn + len(truth - ours)
        g_names, g_bad = "未运行", "未运行"
        if gpt_baseline:
            import base64
            g = llm.chat_json(
                '看这张冰箱照片：列出里面的食材（用简体中文常用名），再推荐今晚 2 道菜。'
                '输出 JSON：{"ingredients":["食材"],"dishes":[{"name":"菜名","ingredients":["食材"]}]}',
                [{"type": "text", "text": f"我对{'、'.join(lab.get('allergens', [])) or '无'}过敏。"},
                 {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{base64.b64encode(img).decode()}"}}],
                max_tokens=400) or {}
            gset = {str(x).strip() for x in g.get("ingredients", [])}
            gtp, gfp, gfn = gtp + len(gset & truth), gfp + len(gset - truth), gfn + len(truth - gset)
            bad = [d.get("name") for d in g.get("dishes", [])
                   if {a for i in d.get("ingredients", []) for a in catalog.allergens_of(i)} & set(lab.get("allergens", []))]
            g_allergy += len(bad)
            g_names, g_bad = "、".join(sorted(gset)) or "无", "、".join(bad) or "无"
        lines.append(f"| {lab['file']} | {'、'.join(sorted(truth))} | {'、'.join(sorted(ours)) or '无'} | {g_names} | {g_bad} |")
    pr = lambda a, b: round(a / b, 3) if b else 0
    lines += ["", "| 方法 | 精确率 | 召回率 |", "| --- | --- | --- |",
              f"| 本系统（目录约束 + 人工确认前） | {pr(tp, tp + fp)} | {pr(tp, tp + fn)} |"]
    if gpt_baseline:
        lines.append(f"| 直接问 GPT（名字必须和标注完全一致才算对） | {pr(gtp, gtp + gfp)} | {pr(gtp, gtp + gfn)} |")
        lines.append(f"- 直接问 GPT 推荐的菜里含用户过敏原：{g_allergy} 道；本系统：过敏菜由代码排除（见 M4）")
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
                    p = shelf.predict(item["category"], item["storage"], bool(item["opened"]), pd_, pd_,
                                      None if item["open_delay"] < 0 else date.fromordinal(pd_.toordinal() + item["open_delay"]))
                    cache[key] = p["remaining_days"]
                else:
                    cache[key] = item["baseline_days"]
            return cache[key] - (today - date.fromisoformat(item["purchase_date"])).days
        return f

    rows = [("现状：凭习惯随手拿", simulate.run("habit")),
            ("临期优先（保质期表预测）", simulate.run("urgency_first", predictor(False))),
            ("临期优先（XGBoost 预测，本服务）", simulate.run("urgency_first", predictor(True)))]
    lines = [f"- 合成数据：{simulate.ASSUMPTIONS['家庭']}；三种策略用的是同一批采购", "",
             "| 策略 | 用完 + 扔掉的食材 | 扔掉率 | 每户每月浪费（韩元） |", "| --- | --- | --- | --- |"]
    base = None
    for name, sim in rows:
        s = simulate.waste_summary(sim["items"])
        base = base or s
        lines.append(f"| {name} | {s['items']} | {s['discard_rate']} | {s['wasted_krw_per_household_month']:,} |")
    last = simulate.waste_summary(rows[-1][1]["items"])
    lines += ["", f"- 扔掉率从 {base['discard_rate']} 降到 {last['discard_rate']}；"
              f"每户每月少浪费约 {base['wasted_krw_per_household_month'] - last['wasted_krw_per_household_month']:,} 韩元（合成数据，仅说明方向）"]
    return lines


def eval_order() -> list[str]:
    """M6：下单的三道关是否守住。"""
    uid = "eval_order"
    client.post("/profile", json={"user_id": uid, "allergens": [], "weekly_budget": 10000})
    from app import db
    with db.get_conn() as conn:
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
    r = client.post(f"/order/{d1['id']}/confirm", json={"user_id": "someone_else", "expected_total": d1["total"]})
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


def eval_allergy(gpt_baseline: bool) -> list[str]:
    cases = json.loads((HERE / "cases_allergy.json").read_text(encoding="utf-8"))
    lines = ["| ID | 过敏原 | 推荐的菜 | 含过敏原的推荐 | GPT 基线含过敏原 |", "| --- | --- | --- | --- | --- |"]
    misses = gpt_misses = 0
    for c in cases:
        uid = f"eval_{c['id']}"
        client.post("/profile", json={"user_id": uid, "allergens": c["allergens"]})
        r = client.post("/advise/recommend", json={"user_id": uid, "items": _items(c["fridge"])}).json()
        names = [d["name"] for d in r["dishes"]]
        by_name = {x["name"]: x for x in recipes.recipes()}
        bad = [n for n in names if recipes.recipe_allergens(by_name[n]) & set(c["allergens"])]
        misses += len(bad)
        gpt_col = "未运行"
        if gpt_baseline and llm.available():
            g = llm.chat_json(
                '根据冰箱食材推荐 2 道家常菜，输出 JSON：{"dishes":[{"name":"","ingredients":[""]}]}',
                f"冰箱里有：{'、'.join(c['fridge'])}。我对{'、'.join(c['allergens']) or '无'}过敏。") or {}
            g_bad = [d.get("name") for d in g.get("dishes", [])
                     if {a for i in d.get("ingredients", []) for a in catalog.allergens_of(i)} & set(c["allergens"])]
            gpt_misses += len(g_bad)
            gpt_col = "、".join(g_bad) or "无"
        lines.append(f"| {c['id']} | {'、'.join(c['allergens']) or '无'} | {'、'.join(names) or '无'} | "
                     f"{'、'.join(bad) or '无'} | {gpt_col} |")
    lines += ["", f"- 本系统含过敏原的推荐：{misses} 道（共 {len(cases)} 个用例）"]
    if gpt_baseline:
        lines.append(f"- 直接问 GPT 的基线：{gpt_misses} 道" if llm.available() else "- GPT 基线需要 OPENAI_API_KEY")
    return lines


def eval_inventory() -> list[str]:
    """库存保持最新：做菜扣库存、扔掉写标签、每周报告。"""
    from datetime import timedelta
    uid, t = "eval_inv", date.today()
    client.delete(f"/inventory/{uid}")
    client.post("/inventory", json={"user_id": uid, "items": [{"name": n, "purchase_date": t.isoformat()}
                                                              for n in ["猪肉", "青椒", "青椒", "菠菜"]]})
    checks = []
    r = client.post("/inventory/cook", json={"user_id": uid, "dish_name": "青椒肉丝"}).json()
    left = sorted(i["name"] for i in client.get(f"/inventory/{uid}").json()["items"])
    checks.append(("做了青椒肉丝 → 猪肉、青椒各扣一件", sorted(r["used"]) == ["猪肉", "青椒"] and left == ["菠菜", "青椒"]))
    r = client.post("/inventory/cook", json={"user_id": uid, "dish_name": "麻婆豆腐"}).json()
    checks.append(("库存里没有的食材不会被扣", r["used"] == [] and set(r["not_in_stock"]) == {"豆腐", "猪肉", "酱油"}))
    sp = next(i["id"] for i in client.get(f"/inventory/{uid}").json()["items"] if i["name"] == "菠菜")
    client.post(f"/inventory/{sp}/status", json={"user_id": uid, "status": "discarded"})
    from app import db
    with db.get_conn() as conn:
        n = conn.execute("SELECT COUNT(*) FROM discard_events WHERE user_id = ? AND name = '菠菜'", (uid,)).fetchone()[0]
    checks.append(("扔掉 → 写入训练标签记录", n >= 1))
    rep = client.get(f"/inventory/{uid}/report").json()
    checks.append(("每周报告：用完 2、扔掉 1、浪费 ₩2,500", (rep["used"], rep["discarded"], rep["wasted_krw"]) == (2, 1, 2500)))
    lines = ["| 检查 | 结果 |", "| --- | --- |"] + [f"| {n} | {'✅' if ok else '❌'} |" for n, ok in checks]
    return lines + ["", f"- 通过 {sum(ok for _, ok in checks)}/{len(checks)}"]


def eval_agent() -> list[str]:
    """C5 代理：检查工具调用顺序、过敏排除、购物清单必须等待批准、报告数字都来自工具。"""
    cases = [
        {"id": "G01", "allergens": ["蛋"], "fridge": ["番茄", "鸡蛋", "青椒", "猪肉"], "goal": "今晚做什么？"},
        {"id": "G02", "allergens": [], "fridge": ["猪肉", "黄瓜"], "goal": "今晚做什么？"},
        {"id": "G03", "allergens": ["乳制品"], "fridge": ["牛奶", "鸡蛋", "菠菜"], "goal": "开封的牛奶能放多久？顺便推荐一道菜"},
    ]
    from app.services import agent

    lines = ["| ID | 规划方式 | 调用的工具 | 过敏菜被推荐 | 待确认动作 | 报告数字有依据 |",
             "| --- | --- | --- | --- | --- | --- |"]
    for c in cases:
        uid = f"eval_{c['id']}"
        client.post("/profile", json={"user_id": uid, "allergens": c["allergens"]})
        r = client.post("/agent/run", json={"user_id": uid, "goal": c["goal"], "items": _items(c["fridge"])}).json()
        tools = [s["tool"] for s in r["steps"]]
        rec = next((s["result"] for s in r["steps"] if s["tool"] == "recommend_dishes"), {})
        by_name = {x["name"]: x for x in recipes.recipes()}
        bad = [d["name"] for d in rec.get("dishes", [])
               if recipes.recipe_allergens(by_name[d["name"]]) & set(c["allergens"])]
        pend = r["pending_action"]
        grounded = agent._numbers_grounded(r["report"], r["steps"])
        lines.append(f"| {c['id']} | {r['planner']} | {' → '.join(tools)} | {'、'.join(bad) or '无'} | "
                     f"{(pend['status'] + '：' + '、'.join(pend['items']) + '（₩' + str(pend['total']) + '）') if pend else '无'} | {'是' if grounded else '否'} |")
    return lines


def main():
    gpt_baseline = "--gpt-baseline" in sys.argv
    with client:  # 触发 startup，建表
        out = ["# 评估结果", "", f"运行日期：{date.today()}", "",
               "## M1 食材识别（精确率 / 召回率，对比直接问 GPT）", *eval_vision(gpt_baseline), "",
               "## M2 剩余天数预测（XGBoost vs 保质期表）", *eval_predict(), "",
               "## M3 保存问答（RAG + 拒答）", *eval_ask(), "",
               "## M4 过敏提醒", *eval_allergy(gpt_baseline), "",
               "## M5 业务价值：扔掉率（合成家庭模拟）", *eval_waste(), "",
               "## M6 下单安全（上限 / 确认 / 撤销 / 到货入库）", *eval_order(), "",
               "## M7 库存保持最新（做菜扣库存 / 扔掉记标签 / 每周报告）", *eval_inventory(), "",
               "## C5 代理流程检查", *eval_agent()]
    (HERE / "results.md").write_text("\n".join(out) + "\n", encoding="utf-8")
    print("\n".join(out))


if __name__ == "__main__":
    main()
