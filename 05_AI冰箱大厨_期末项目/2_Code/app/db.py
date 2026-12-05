"""C4 数据存储：用户档案、冰箱库存、下单记录（SQLite，换 MariaDB 只需改 get_conn）。

表结构就是“把 GPT 的识别结果结构化”的落点：
  profiles        用户过敏原 + 每周采购上限
  inventory       用户确认后的每一样食材（类别、购买日、保存方式、是否开封、状态：在库 / 已用完 / 已扔掉）
  discard_events  “扔掉了”的记录 = 剩余天数模型的真实标签来源
  orders          生鲜下单（草案 → 确认 → 可撤销），带消费上限检查
"""
import json
import sqlite3
from datetime import date, datetime
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent.parent / "data" / "fridge.db"
DEFAULT_WEEKLY_BUDGET = 30000  # 韩元；单人家庭一周生鲜补货的默认上限，用户可改


def get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    with get_conn() as conn:
        conn.executescript(
            f"""
            CREATE TABLE IF NOT EXISTS profiles (
                user_id       TEXT PRIMARY KEY,
                allergens     TEXT NOT NULL DEFAULT '[]',
                weekly_budget INTEGER NOT NULL DEFAULT {DEFAULT_WEEKLY_BUDGET}
            );
            CREATE TABLE IF NOT EXISTS inventory (
                id            INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id       TEXT NOT NULL,
                name          TEXT NOT NULL,
                category      TEXT NOT NULL,
                storage       TEXT NOT NULL,
                opened        INTEGER NOT NULL DEFAULT 0,
                opened_date   TEXT,
                purchase_date TEXT NOT NULL,
                source        TEXT NOT NULL,            -- photo / manual / order
                confidence    REAL,
                status        TEXT NOT NULL DEFAULT 'in_stock',  -- in_stock / used / discarded
                closed_date   TEXT,
                created_at    TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS discard_events (
                id            INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id       TEXT,
                name          TEXT,
                category      TEXT,
                storage       TEXT,
                opened        INTEGER,
                purchase_date TEXT,
                discard_date  TEXT
            );
            CREATE TABLE IF NOT EXISTS orders (
                id               TEXT PRIMARY KEY,
                user_id          TEXT NOT NULL,
                dish_name        TEXT,
                items            TEXT NOT NULL,          -- JSON：[{{name, qty, unit, unit_price, subtotal}}]
                total            INTEGER NOT NULL,
                weekly_budget    INTEGER NOT NULL,
                spent_before     INTEGER NOT NULL,
                status           TEXT NOT NULL,          -- pending_confirm / over_budget / confirmed / cancelled / delivered
                platform_order_id TEXT,
                referral_fee     INTEGER NOT NULL DEFAULT 0,
                created_at       TEXT NOT NULL,
                confirmed_at     TEXT,
                cancel_deadline  TEXT,
                cancelled_at     TEXT,
                delivered_at     TEXT
            );
            """
        )
        ocols = {r["name"] for r in conn.execute("PRAGMA table_info(orders)")}
        if "delivered_at" not in ocols:
            conn.execute("ALTER TABLE orders ADD COLUMN delivered_at TEXT")
        cols = {r["name"] for r in conn.execute("PRAGMA table_info(profiles)")}
        if "weekly_budget" not in cols:  # 旧版数据库升级
            conn.execute(f"ALTER TABLE profiles ADD COLUMN weekly_budget INTEGER NOT NULL DEFAULT {DEFAULT_WEEKLY_BUDGET}")


# ---------------- 档案 ----------------
def save_profile(user_id: str, allergens: list[str], weekly_budget: int = DEFAULT_WEEKLY_BUDGET) -> None:
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO profiles(user_id, allergens, weekly_budget) VALUES(?, ?, ?) "
            "ON CONFLICT(user_id) DO UPDATE SET allergens = excluded.allergens, weekly_budget = excluded.weekly_budget",
            (user_id, json.dumps(allergens, ensure_ascii=False), weekly_budget),
        )


def load_profile(user_id: str) -> dict:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM profiles WHERE user_id = ?", (user_id,)).fetchone()
    if not row:
        return {"user_id": user_id, "allergens": [], "weekly_budget": DEFAULT_WEEKLY_BUDGET}
    return {"user_id": user_id, "allergens": json.loads(row["allergens"]), "weekly_budget": row["weekly_budget"]}


def load_allergens(user_id: str) -> list[str]:
    return load_profile(user_id)["allergens"]


# ---------------- 库存 ----------------
def add_inventory(user_id: str, items: list[dict], source: str) -> list[int]:
    now = datetime.now().isoformat(timespec="seconds")
    ids = []
    with get_conn() as conn:
        for it in items:
            cur = conn.execute(
                "INSERT INTO inventory(user_id, name, category, storage, opened, opened_date, purchase_date, "
                "source, confidence, created_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
                (user_id, it["name"], it["category"], it["storage"], int(it["opened"]),
                 _iso(it.get("opened_date")), _iso(it["purchase_date"]), source, it.get("confidence"), now),
            )
            ids.append(cur.lastrowid)
    return ids


def list_inventory(user_id: str, status: str | None = "in_stock") -> list[dict]:
    sql, args = "SELECT * FROM inventory WHERE user_id = ?", [user_id]
    if status:
        sql += " AND status = ?"
        args.append(status)
    with get_conn() as conn:
        return [dict(r) for r in conn.execute(sql + " ORDER BY id", args)]


def close_inventory(user_id: str, item_id: int, status: str, when: date) -> dict | None:
    """标记“已用完 / 已扔掉”。扔掉的同时写一条 discard_events（以后训练模型的真实标签）。"""
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM inventory WHERE id = ? AND user_id = ? AND status = 'in_stock'",
                           (item_id, user_id)).fetchone()
        if row is None:
            return None
        conn.execute("UPDATE inventory SET status = ?, closed_date = ? WHERE id = ?", (status, when.isoformat(), item_id))
        if status == "discarded":
            conn.execute(
                "INSERT INTO discard_events(user_id, name, category, storage, opened, purchase_date, discard_date) "
                "VALUES(?,?,?,?,?,?,?)",
                (user_id, row["name"], row["category"], row["storage"], row["opened"], row["purchase_date"],
                 when.isoformat()),
            )
    return {**dict(row), "status": status, "closed_date": when.isoformat()}


def cook_dish(user_id: str, ingredients: list[str], when: date, ranked_ids: list[int]) -> list[dict]:
    """做了一道菜：每样用到的食材关掉一件（ranked_ids 已按“最该先用”排好序）。"""
    closed, used_names = [], set()
    with get_conn() as conn:
        for item_id in ranked_ids:
            row = conn.execute("SELECT * FROM inventory WHERE id = ? AND user_id = ? AND status = 'in_stock'",
                               (item_id, user_id)).fetchone()
            if row is None or row["name"] not in ingredients or row["name"] in used_names:
                continue
            conn.execute("UPDATE inventory SET status = 'used', closed_date = ? WHERE id = ?", (when.isoformat(), item_id))
            used_names.add(row["name"])
            closed.append({**dict(row), "status": "used", "closed_date": when.isoformat()})
    return closed


def closed_between(user_id: str, start: date, end: date) -> list[dict]:
    """[start, end) 之间被用完 / 扔掉的食材。"""
    with get_conn() as conn:
        return [dict(r) for r in conn.execute(
            "SELECT * FROM inventory WHERE user_id = ? AND status IN ('used', 'discarded') "
            "AND closed_date >= ? AND closed_date < ? ORDER BY closed_date", (user_id, start.isoformat(), end.isoformat()))]


def clear_inventory(user_id: str) -> int:
    with get_conn() as conn:
        return conn.execute("DELETE FROM inventory WHERE user_id = ?", (user_id,)).rowcount


# ---------------- 下单 ----------------
def save_order(order: dict) -> None:
    cols = list(order.keys())
    vals = [json.dumps(v, ensure_ascii=False) if k == "items" else v for k, v in order.items()]
    with get_conn() as conn:
        conn.execute(f"INSERT OR REPLACE INTO orders({','.join(cols)}) VALUES({','.join('?' * len(cols))})", vals)


def load_order(order_id: str) -> dict | None:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
    return _order(row) if row else None


def list_orders(user_id: str) -> list[dict]:
    with get_conn() as conn:
        return [_order(r) for r in conn.execute("SELECT * FROM orders WHERE user_id = ? ORDER BY created_at DESC", (user_id,))]


def spent_since(user_id: str, since: str) -> int:
    with get_conn() as conn:
        row = conn.execute("SELECT COALESCE(SUM(total), 0) AS s FROM orders WHERE user_id = ? AND status = 'confirmed' "
                           "AND confirmed_at >= ?", (user_id, since)).fetchone()
    return int(row["s"])


def _order(row) -> dict:
    d = dict(row)
    d["items"] = json.loads(d["items"])
    return d


def _iso(v):
    return v.isoformat() if hasattr(v, "isoformat") else v
