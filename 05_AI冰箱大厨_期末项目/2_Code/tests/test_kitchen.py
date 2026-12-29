"""No real keys, live photos, persistent inventory, or external orders are used in these tests."""

import base64
import io
import json
import os
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient
from PIL import Image

from app.main import app, cost, db
from app.services import agent, catalog, grocery, llm, rag, recipes, shelf, vision

DAY = date(2026, 3, 8)
UID = "test_kitchen"


def batch(name, age=0, **fields):
    return dict(name=name, purchase_date=(DAY - timedelta(days=age)).isoformat(), **fields)


def sample_image():
    buf = io.BytesIO()
    meta = Image.Exif()
    meta[270] = "do-not-send"
    Image.new("RGB", (1650, 100), "blue").save(buf, format="JPEG", exif=meta)
    return buf.getvalue()


def completion(obj):
    return httpx.Response(
        200,
        request=httpx.Request("POST", llm.ENDPOINT),
        json={
            "usage": {"prompt_tokens": 80, "completion_tokens": 16, "prompt_cache_hit_tokens": 20},
            "choices": [{"message": {"content": json.dumps(obj)}}],
        },
    )


class Kitchen(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        root = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        for module, key, file in (
            (db, "DB_PATH", "kitchen.db"),
            (cost, "LOG_PATH", "cost.csv"),
            (agent, "LOG_PATH", "agent.jsonl"),
            (grocery, "LOG_PATH", "orders.jsonl"),
        ):
            stack.enter_context(patch.object(module, key, root / file))
        stack.enter_context(
            patch.dict(
                os.environ,
                {
                    "DEEPSEEK_API_KEY": "",
                    "PRICE_IN_PER_M": "",
                    "PRICE_OUT_PER_M": "",
                    "RAG_REFUSE_THRESHOLD": "0.08",
                    "DEEPSEEK_MODEL": "",
                },
            )
        )
        self.http = stack.enter_context(
            patch("app.services.llm.httpx.post", side_effect=AssertionError("network"))
        )
        self.client = stack.enter_context(TestClient(app))

    def post(self, path, status=200, **data):
        r = self.client.post(path, json={"user_id": UID, **data})
        self.assertEqual(r.status_code, status, r.text)
        return r.json()

    def add(self, *items):
        return self.post("/inventory", items=list(items), today=str(DAY))["ids"]

    def draft(self, *names):
        return self.post("/order/draft", items=list(names))

    def confirm(self, order, status=200):
        return self.post(f"/order/{order['id']}/confirm", status=status, expected_total=order["total"])

    def test_old_database_migrates_twice_without_losing_rows(self):
        with db.connection() as con:
            con.executescript("""
                DROP TABLE profiles;
                CREATE TABLE profiles(user_id TEXT PRIMARY KEY, allergens TEXT);
                INSERT INTO profiles VALUES('demo', '["鸡蛋"]');
                DROP INDEX agent_order;
                ALTER TABLE inventory DROP COLUMN use_by;
                ALTER TABLE orders DROP COLUMN agent_run_id;
                ALTER TABLE orders DROP COLUMN delivered_at;
                ALTER TABLE orders DROP COLUMN stock_date;
                ALTER TABLE orders DROP COLUMN dish_names;
            """)
        db.init_db()
        db.init_db()
        self.assertEqual(
            db.load_profile("demo"), {"user_id": "demo", "allergens": ["蛋"], "weekly_budget": 30000}
        )
        self.add(batch("番茄"))
        self.confirm(self.draft("黄瓜"))

    def plan(self, *names, status=200):
        return self.post("/advise/meal-plan", status=status, today=str(DAY), dish_names=list(names))

    def plan_draft(self, plan, status=200, **overrides):
        data = {
            "today": str(DAY),
            "dish_names": plan["selected"],
            "expected_items": [i["name"] for i in plan["ingredients"] if not i["in_stock"]],
            "expected_total": plan["total"],
        }
        return self.post("/order/meal-draft", status=status, **{**data, **overrides})

    def test_meal_shared_ingredient_and_empty_fridge(self):
        pair = ["番茄炒蛋", "胡萝卜炒蛋"]
        plan = self.plan(*pair, pair[0])
        self.assertEqual(len(plan["choices"]), len(recipes.recipes()))
        self.assertEqual(plan["selected"], pair)
        self.assertEqual(len(plan["ingredients"]), 3)
        self.assertEqual(plan["total"], 3000 + 4500 + 1500)
        egg = next(i for i in plan["ingredients"] if i["name"] == "鸡蛋")
        self.assertEqual((egg["dishes"], egg["in_stock"], egg["unit"]), (pair, False, "10个"))
        self.assertEqual(db.list_orders(UID), [])
        self.assertEqual(db.list_inventory(UID), [])
        self.http.assert_not_called()

    def test_meal_counts_only_available_batches_and_does_not_consume(self):
        self.add(batch("鸡蛋", 90), batch("番茄", 3, use_by=str(DAY - timedelta(days=1))), batch("番茄"))
        first = self.plan("番茄炒蛋", "菠菜蛋汤")
        self.assertEqual(first["total"], 7000)
        self.add(batch("鸡蛋", use_by=str(DAY)), batch("菠菜"))
        second = self.plan("番茄炒蛋", "菠菜蛋汤")
        self.assertEqual(second["total"], 0)
        self.assertTrue(next(i for i in second["ingredients"] if i["name"] == "鸡蛋")["soon"])
        self.assertEqual(len(db.list_inventory(UID)), 5)
        self.plan_draft(first, 409)
        self.assertFalse(db.list_orders(UID))

    def test_meal_allergy_filter_and_change_after_preview_and_after_draft(self):
        self.add(batch("鸡蛋"))
        preview = self.plan("番茄炒蛋", "菠菜蛋汤")
        order = self.plan_draft(preview)
        self.post("/profile", allergens=["鸡蛋"])
        options = self.plan()
        self.assertGreater(options["excluded_count"], 0)
        self.assertTrue(all("鸡蛋" not in r["ingredients"] for r in options["choices"]))
        self.plan("番茄炒蛋", status=409)
        self.plan_draft(preview, 409)
        self.confirm(order, 409)
        self.assertEqual(len(db.list_orders(UID)), 1)
        self.assertEqual(db.load_order(order["id"])["status"], "pending_confirm")
        db.save_profile(UID, ["未知标签"])
        self.plan(status=409)

    def test_meal_stale_preview_and_draft(self):
        pair = ["番茄炒蛋", "胡萝卜炒蛋"]
        self.add(batch("番茄"))
        plan = self.plan(*pair)
        self.plan_draft(plan, 409, expected_total=1)
        self.plan_draft(plan, 409, expected_items=["鸡蛋", "黄瓜"])
        self.plan_draft(plan, 422, items=["黄瓜"])
        self.plan_draft(plan, 422, dish_names=[])
        self.plan("无此菜谱", status=404)
        self.plan(*(["番茄炒蛋"] * 17), status=422)
        self.assertFalse(db.list_orders(UID))
        order = self.plan_draft(plan)
        self.add(batch("鸡蛋"))
        self.plan_draft(plan, 409)
        self.confirm(order, 409)
        self.assertEqual(grocery.budget(UID)["spent"], 0)

    def test_meal_budget_user_isolation_and_delivery(self):
        self.add(batch("番茄"), batch("胡萝卜"))
        self.post("/profile", weekly_budget=3000)
        plan = self.plan("番茄炒蛋", "胡萝卜炒蛋")
        self.assertEqual((plan["available"], plan["total"]), (3000, 4500))
        order = self.plan_draft(plan)
        self.assertEqual(order["status"], "over_budget")
        self.assertEqual(order["dish_names"], plan["selected"])
        self.assertEqual(len(order["items"]), 1)
        self.confirm(order, 409)
        self.post(f"/order/{order['id']}/confirm", user_id="other", expected_total=4500, status=404)
        self.post("/profile", weekly_budget=4500)
        self.confirm(order)
        self.confirm(order, 409)
        self.post(f"/order/{order['id']}/deliver", today=str(DAY))
        self.assertEqual(len(db.list_inventory(UID)), 3)
        self.assertEqual(self.plan(*plan["selected"])["total"], 0)
        self.assertEqual(db.list_orders(UID)[0]["dish_names"], plan["selected"])
        self.assertEqual(grocery.budget(UID)["spent"], 4500)
        self.http.assert_not_called()

    def test_duplicate_name_and_expired_batches(self):
        old, fresh, early, egg = self.add(
            batch("番茄", 20), batch("番茄"), batch("番茄", 1, use_by=str(DAY)), batch("鸡蛋")
        )
        r = self.post("/advise/recommend", today=str(DAY), on_hand_only=True)
        self.assertIn("番茄", r["expired"])
        self.assertEqual(r["remaining"]["番茄"], 0)
        d = r["dishes"][0]
        self.assertEqual(d["name"], "番茄炒蛋")
        self.assertEqual(set(d["batch_ids"]), {early, egg})
        self.post("/inventory/cook", today=str(DAY), dish_name=d["name"], batch_ids=d["batch_ids"])
        self.assertEqual([x["id"] for x in db.list_inventory(UID)], [old, fresh])

    def test_replayed_cook_cannot_consume_a_second_batch(self):
        self.add(batch("番茄"), batch("番茄"), batch("鸡蛋"), batch("鸡蛋"))
        d = self.post("/advise/recommend", today=str(DAY), on_hand_only=True)["dishes"][0]
        for code in (200, 409):
            self.post(
                "/inventory/cook", status=code, today=str(DAY), dish_name=d["name"], batch_ids=d["batch_ids"]
            )
        self.assertEqual(len(db.list_inventory(UID)), 2)

    def test_missing_ingredients_and_allergens_cannot_partly_deduct(self):
        self.add(batch("猪肉"))
        self.post("/inventory/cook", status=409, today=str(DAY), dish_name="青椒肉丝")
        self.add(batch("豆腐"), batch("酱油"))
        self.post("/profile", allergens=["黄豆"])
        self.post("/inventory/cook", status=409, today=str(DAY), dish_name="麻婆豆腐")
        self.post("/order/draft", status=409, items=["豆腐"])
        self.assertEqual(len(db.list_inventory(UID)), 3)
        r = self.post("/advise/recommend", today=str(DAY))
        self.assertNotIn("豆腐", r["use_first"])
        self.assertNotIn("麻婆豆腐", [d["name"] for d in r["dishes"]])

    def test_constraints_and_explicit_empty_list(self):
        for bad in [
            batch("鸡蛋", storage="freezer"),
            batch("虾", storage="pantry"),
            batch("猪肉", category="fruit"),
            batch("牛奶", -1),
            batch("菠菜", confidence=2),
            batch("番茄", opened_date=str(DAY)),
            batch("牛奶", opened=True, opened_date="2025-03-01"),
            batch("白纸", category="vegetable"),
        ]:
            self.post("/inventory", status=422, items=[bad], today=str(DAY))
        self.post("/profile", status=422, allergens=["未知标签"])
        self.add(batch("豆腐"))
        self.post("/advise/recommend", status=404, today=str(DAY), items=[])
        self.post("/order/draft", status=422, dish_name="菠菜豆腐汤", items=["牛肉"])

    def test_old_batch_range_and_open_date(self):
        row = self.post("/predict", today=str(DAY), items=[batch("鸡蛋", 90)])["results"][0]
        self.assertLessEqual(row["low"], row["remaining_days"])
        self.assertLessEqual(row["remaining_days"], row["high"])
        (i,) = self.add(batch("豆腐", 2))
        self.post(f"/inventory/{i}/open", status=422, today=str(DAY), opened_date="2025-01-01")
        self.post(f"/inventory/{i}/open", today=str(DAY), opened_date=str(DAY))
        self.post(f"/inventory/{i}/open", status=409, today=str(DAY), opened_date=str(DAY))
        row = self.client.get(f"/inventory/{UID}?today={DAY}").json()["items"][0]
        self.assertTrue(row["opened"])
        self.assertLessEqual(row["remaining_days"], 3)
        r = self.client.post(
            f"/inventory/{i}/status", json={"user_id": UID, "status": "used", "when": "2025-01-01"}
        )
        self.assertEqual(r.status_code, 422)
        self.assertIn("早于", r.json()["detail"])

    def test_weekly_history_survives_clear(self):
        i, j = self.add(batch("鸡蛋"), batch("豆腐"))
        r = self.client.post(
            f"/inventory/{i}/status", json={"user_id": UID, "status": "discarded", "when": str(DAY)}
        )
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.client.delete(f"/inventory/{UID}").json()["deleted"], 1)
        self.assertEqual(self.client.get(f"/inventory/{UID}/report?today={DAY}").json()["wasted_krw"], 4500)

    def test_budget_after_delivery_and_profile_change(self):
        self.post("/profile", weekly_budget=6000)
        one, two = self.draft("番茄"), self.draft("黄瓜")
        self.confirm(one)
        self.post(f"/order/{one['id']}/deliver")
        self.post(f"/order/{one['id']}/deliver", status=409)
        self.assertEqual(grocery.budget(UID)["spent"], one["total"])
        self.post("/profile", weekly_budget=3100)
        self.confirm(two, 409)
        self.post("/profile", weekly_budget=4500)
        self.confirm(two)
        self.assertEqual(grocery.budget(UID)["available"], 0)
        self.assertEqual(len(db.list_inventory(UID)), 1)

    def test_changed_allergy_and_stale_dish_draft(self):
        self.add(batch("番茄"))
        d = self.post("/order/draft", today=str(DAY), dish_name="番茄炒蛋")
        self.post("/profile", allergens=["鸡蛋"])
        self.confirm(d, 409)
        self.post("/profile", allergens=[])
        self.add(batch("鸡蛋"))
        self.confirm(d, 409)

    def test_simultaneous_confirm_and_delivery(self):
        self.post("/profile", weekly_budget=3000)
        orders = [self.draft("番茄"), self.draft("番茄")]

        def attempt(op, o):
            try:
                return op(o)
            except grocery.OrderError as e:
                self.assertEqual(e.status, 409)
                return None

        with ThreadPoolExecutor(max_workers=2) as pool:
            confirmed = list(
                pool.map(lambda o: attempt(lambda x: grocery.confirm(x["id"], UID, x["total"]), o), orders)
            )
            self.assertEqual(sum(bool(x) for x in confirmed), 1)
            selected = next(x for x in confirmed if x)
            delivered = list(
                pool.map(lambda o: attempt(lambda x: grocery.deliver(x["id"], UID, DAY), o), [selected] * 2)
            )
            self.assertEqual(sum(bool(x) for x in delivered), 1)
        self.assertEqual(len(db.list_inventory(UID)), 1)

    def test_delivery_rollback_and_cancel_deadline(self):
        d = self.draft("青椒")
        self.confirm(d)
        with patch.object(db, "save_order", side_effect=sqlite3.OperationalError("test")):
            with self.assertRaises(sqlite3.OperationalError):
                grocery.deliver(d["id"], UID, DAY)
        self.assertEqual(db.list_inventory(UID), [])
        self.assertEqual(db.load_order(d["id"])["status"], "confirmed")
        with patch.object(grocery, "_now", return_value=datetime.now() + timedelta(minutes=31)):
            self.post(f"/order/{d['id']}/cancel", status=409)
        with patch.object(grocery, "_now", return_value=datetime.now() + timedelta(days=8)):
            self.assertEqual(grocery.budget(UID)["spent"], 0)

    def test_agent_combines_only_on_explicit_request_and_rechecks_at_approval(self):
        self.add(batch("番茄"), batch("胡萝卜"))
        for goal in ("推荐两道菜", "推荐两道菜，不用买", "推荐两道菜，别列购物清单"):
            self.assertIsNone(self.post("/agent/run", today=str(DAY), goal=goal)["pending_action"])
        self.assertFalse(db.list_orders(UID))
        with patch.object(llm, "chat_json", return_value={"mode": "dishes", "limit": 1}):
            run = self.post("/agent/run", goal="推荐两道菜，帮我合并购物清单", today=str(DAY))
        action = run["pending_action"]
        self.assertEqual(action["items"], ["鸡蛋"])
        self.assertEqual(action["total"], 4500)
        self.assertIn("合并缺料", run["report"])
        self.assertEqual(len(db.list_orders(UID)), 1)
        order = db.load_order(action["order_id"])
        self.assertEqual(set(order["dish_names"]), {"番茄炒蛋", "胡萝卜炒蛋"})
        self.assertEqual(order["status"], "pending_confirm")
        self.add(batch("鸡蛋"))
        self.post("/agent/approve", status=409, run_id=run["run_id"], approved=True, expected_total=4500)
        self.assertEqual(grocery.budget(UID)["spent"], 0)

    def test_agent_two_dishes_with_first_complete_and_temporary_inventory(self):
        inputs = [batch("番茄"), batch("鸡蛋")]
        run = self.post("/agent/run", today=str(DAY), items=inputs, goal="推荐两道菜，列购物清单")
        action = run["pending_action"]
        self.assertEqual(len(action["items"]), 1)
        self.assertNotIn("鸡蛋", action["items"])
        self.assertNotIn("番茄", action["items"])
        self.assertIsNone(db.load_order(action["order_id"])["stock_date"])
        self.post("/agent/approve", run_id=run["run_id"], approved=False)
        self.assertEqual(db.load_order(action["order_id"])["status"], "cancelled")

    def test_agent_cannot_expand_a_single_dish_via_model_limit(self):
        self.add(batch("猪肉"))
        with patch.object(llm, "chat_json", return_value={"mode": "dishes", "limit": 3}):
            run = self.post("/agent/run", goal="推荐一道菜，列购物清单", today=str(DAY))
        order = db.load_order(run["pending_action"]["order_id"])
        self.assertIsNone(order["dish_names"])
        self.assertEqual(order["dish_name"], "青椒肉丝")

    def test_agent_exact_approval_once(self):
        self.add(batch("猪肉"))
        for goal in ("今晚吃什么", "推荐菜但不要买东西", "只用冰箱里的食材"):
            r = self.post("/agent/run", today=str(DAY), goal=goal)
            self.assertIsNone(r["pending_action"])
        self.assertEqual(db.list_orders(UID), [])
        r = self.post("/agent/run", today=str(DAY), goal="推荐菜并帮我列购物清单")
        run, total = r["run_id"], r["pending_action"]["total"]
        self.post("/agent/approve", status=422, run_id=run, approved=True)
        self.post(
            "/agent/approve", status=404, user_id="other", run_id=run, approved=True, expected_total=total
        )
        self.post("/agent/approve", status=409, run_id=run, approved=True, expected_total=1)
        self.post("/agent/approve", run_id=run, approved=True, expected_total=total)
        self.post("/agent/approve", status=409, run_id=run, approved=False)
        self.assertEqual(db.list_orders(UID)[0]["status"], "confirmed")

    def test_api_failure_and_untrusted_answers(self):
        os.environ["DEEPSEEK_API_KEY"] = "mock-only"
        self.http.side_effect = httpx.ReadTimeout("do-not-send")
        self.add(batch("番茄"))
        r = self.post("/agent/run", today=str(DAY), goal="推荐菜并告诉我鸡蛋怎么冷藏")
        self.assertEqual(r["planner"], "rule_fallback")
        self.assertNotIn("do-not-send", r["report"])
        self.assertEqual(self.http.call_count, 1)
        self.http.side_effect = None
        for payload in ({"index": -1, "text": "错误数字9999"}, [], {"index": True}, {"index": 1}):
            self.http.return_value = completion(payload)
            answer = self.post("/ask", question="牛奶开封后怎么保存？")
            self.assertNotIn("9999", answer["answer"])
            self.assertTrue(answer["links"][0].startswith("https://"))
        self.http.return_value = completion({"mode": ["draft_shopping_list"]})
        self.assertIsNone(self.post("/agent/run", today=str(DAY), goal="今晚吃什么")["pending_action"])

    def test_provider_privacy_cost_and_offline(self):
        os.environ.update(
            DEEPSEEK_API_KEY="mock-key",
            DEEPSEEK_MODEL="elsewhere",
            PRICE_IN_PER_M="2",
            PRICE_OUT_PER_M="3",
            PRICE_CACHE_HIT_PER_M="1",
        )
        self.http.side_effect = None
        self.http.return_value = completion({"mode": "dishes"})
        self.post("/profile", allergens=["大豆"])
        self.add(batch("鸡蛋"))
        goal = "请为测试推荐晚餐"
        r = self.client.post("/agent/run", json={"user_id": UID, "goal": goal, "today": str(DAY)})
        self.assertEqual(r.json()["planner"], "llm")
        self.assertAlmostEqual(float(r.headers["x-cost-usd"]), 0.000188)
        req = self.http.call_args
        self.assertEqual(req.args[0], "https://api.deepseek.com/chat/completions")
        self.assertFalse(req.kwargs["follow_redirects"])
        self.assertEqual(req.kwargs["json"]["model"], "deepseek-flash")
        payload = json.dumps(req.kwargs["json"], ensure_ascii=False)
        self.assertNotIn(UID, payload)
        self.assertNotIn("mock-key", payload)
        self.assertNotIn("mock-key", self.client.get("/status").text)
        self.client.get("/inventory/" + UID)
        self.draft("黄瓜")
        for file in (cost.LOG_PATH, agent.LOG_PATH, grocery.LOG_PATH):
            log = file.read_text(encoding="utf-8")
            for value in (UID, goal, "mock-key"):
                self.assertNotIn(value, log)

    def test_photos_reencoded_reviewed_and_not_saved(self):
        os.environ.update(DEEPSEEK_API_KEY="mock-key", DEEPSEEK_MODEL="deepseek-v4-pro")
        self.http.side_effect = None
        self.http.return_value = completion(
            {
                "ingredients": [
                    {"name": "番茄", "confidence": 0.99},
                    {"name": "西红柿", "confidence": 0.5},
                    {"name": "鸡蛋", "confidence": "NaN"},
                    {"name": "海马", "confidence": 0.9},
                    42,
                ]
            }
        )
        response = self.client.post(
            "/advise/recognize",
            data={"user_id": UID},
            files={"photo": ("test.jpg", sample_image(), "image/png")},
        )
        rows = response.json()["ingredients"]
        self.assertEqual(len(rows), 2)
        self.assertTrue(all(i["needs_review"] for i in rows))
        self.assertEqual(db.list_inventory(UID), [])
        data = self.http.call_args.kwargs["json"]
        self.assertEqual(data["model"], "deepseek-flash")
        self.assertEqual(data["thinking"], {"type": "disabled"})
        uri = data["messages"][-1]["content"][1]["image_url"]["url"]
        self.assertTrue(uri.startswith("data:image/jpeg;base64,"))
        with Image.open(io.BytesIO(base64.b64decode(uri.split(",")[1]))) as im:
            self.assertFalse(im.getexif())
            self.assertEqual(im.width, 1280)

    def test_invalid_photo_and_local_fallback(self):
        for raw, code in ((b"xxx", 422), (sample_image(), 503)):
            r = self.client.post("/advise/recognize", data={"user_id": UID}, files={"photo": ("a.jpg", raw)})
            self.assertEqual(r.status_code, code)
        with patch.object(vision, "MAX_BYTES", 10):
            r = self.client.post(
                "/advise/recognize", data={"user_id": UID}, files={"photo": ("a.jpg", b"x" * 11)}
            )
            self.assertEqual(r.status_code, 413)
        r = self.client.post("/advise/recognize", data={"user_id": UID, "manual": " 西红柿 、番茄\n鸡蛋"})
        self.assertEqual([item["name"] for item in r.json()["ingredients"]], ["番茄", "鸡蛋"])
        self.http.assert_not_called()

    def test_questions_and_catalog(self):
        cases = json.loads(
            (Path(__file__).resolve().parents[1] / "eval/cases_ask.json").read_text(encoding="utf-8")
        )
        for c in cases:
            result = rag.answer(c["q"])
            self.assertEqual(result["refused"], c["should_refuse"], c)
            self.assertTrue(all(x in result["answer"] for x in c["expect"]), c)
            self.assertEqual(len(result["sources"]), len(result["links"]))
        for q in ("鸡蛋多少钱", "牛奶放了一夜还能喝吗", "电池冷藏能放多久", "今天吃什么菜"):
            self.assertTrue(rag.answer(q)["refused"], q)
        self.assertEqual(set(catalog.ingredients()), set(grocery.price_list()))
        for dish in recipes.recipes():
            self.assertEqual(len(dish["steps"]), 3)
            self.assertLessEqual(set(dish["ingredients"]), set(catalog.ingredients()))

    def test_missing_model_uses_baseline(self):
        with patch.object(shelf, "_model", return_value=(None, None)):
            item = shelf.predict("milk", "fridge", True, DAY, DAY, DAY)
            self.assertEqual(item["method"], "baseline")
            self.assertEqual(item["remaining_days"], 5)

    def test_off_site_post_blocked(self):
        response = self.client.post(
            "/agent/run", json={"user_id": UID, "goal": "测试"}, headers={"origin": "https://example.org"}
        )
        self.assertEqual(response.status_code, 403)
        self.http.assert_not_called()


if __name__ == "__main__":
    unittest.main()
