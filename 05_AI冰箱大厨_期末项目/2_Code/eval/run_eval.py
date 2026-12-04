"""评估脚本：跑测试用例、和基线比较，结果写到 eval/results.md（直接贴进项目文档）。

  M2 剩余天数：模型 MAE vs 基线（保质期表）MAE —— 来自 models/remaining_days.meta.json
  M3 保存问答：关键词正确率、拒答正确率（12 个用例）
  M4 过敏提醒：推荐结果里漏掉的过敏菜数（应为 0）（8 个用例）
     基线（可选）：加 --gpt-baseline 时，同样的用例直接问 GPT，统计 GPT 推荐里含过敏原的菜
  M1 拍照识别：需要组员拍照并标注（eval/photos/labels.json），见 README，脚本里预留了位置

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
from app.services import catalog, llm, recipes  # noqa: E402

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
        "| 方法 | MAE（天） | WAPE | Bias（正 = 高估，危险方向） |",
        "| --- | --- | --- | --- |",
        f"| 基线：保质期表 | {m['baseline_mae']} | {m.get('baseline_wape', '-')} | {m.get('baseline_bias', '-')} |",
        f"| 模型：梯度提升树 | {m['model_mae']} | {m.get('model_wape', '-')} | {m.get('model_bias', '-')} |",
        f"- 服务实际使用：{'模型' if m['use_model'] else '基线'}",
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


def eval_agent() -> list[str]:
    """C5 代理：检查工具调用顺序、过敏排除、购物清单必须等待批准、报告数字都来自工具。"""
    cases = [
        {"id": "G01", "allergens": ["蛋"], "fridge": ["番茄", "鸡蛋", "青椒", "猪肉"], "goal": "今晚做什么？"},
        {"id": "G02", "allergens": [], "fridge": ["猪肉", "黄瓜"], "goal": "今晚做什么？"},
        {"id": "G03", "allergens": ["乳制品"], "fridge": ["牛奶", "鸡蛋", "菠菜"], "goal": "开封的牛奶能放多久？顺便推荐一道菜"},
    ]
    from app.services import agent

    lines = ["| ID | 规划方式 | 调用的工具 | 过敏菜被推荐 | 待批准动作 | 报告数字有依据 |",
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
                     f"{(pend['status'] + '：' + '、'.join(pend['items'])) if pend else '无'} | {'是' if grounded else '否'} |")
    return lines


def main():
    gpt_baseline = "--gpt-baseline" in sys.argv
    with client:  # 触发 startup，建表
        out = ["# 评估结果", "", f"运行日期：{date.today()}", "",
               "## M2 剩余天数预测", *eval_predict(), "",
               "## M3 保存问答（RAG + 拒答）", *eval_ask(), "",
               "## M4 过敏提醒", *eval_allergy(gpt_baseline), "",
               "## C5 代理流程检查", *eval_agent(), "",
               "## M1 拍照识别", "- 待组员拍照并标注后补充（见 README “M1 怎么评估”）。"]
    (HERE / "results.md").write_text("\n".join(out) + "\n", encoding="utf-8")
    print("\n".join(out))


if __name__ == "__main__":
    main()
