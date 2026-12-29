"""SQLite 持久化。跨表的库存和订单操作共享一次写事务，兼容旧版数据库。"""

import json
import sqlite3
from contextlib import closing, contextmanager
from contextvars import ContextVar
from datetime import date, datetime
from pathlib import Path

from app.services import catalog

_current = ContextVar("fridge_connection", default=None)

DB_PATH = Path(__file__).resolve().parent.parent / "data" / "fridge.db"
DEFAULT_WEEKLY_BUDGET = 30000  # 韩元；单人家庭一周生鲜补货的默认上限，用户可改


def get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


@contextmanager
def connection():
    active = _current.get()
    if active is not None:
        yield active
    else:
        with closing(get_conn()) as conn, conn:
            yield conn


@contextmanager
def transaction():
    """在读取预算或批次前就拿到写锁。仅用于同步的本地读写，禁止持锁请求模型。"""
    if _current.get() is not None:
        yield _current.get()
        return
    with connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        token = _current.set(conn)
        try:
            yield conn
        finally:
            _current.reset(token)


def init_db() -> None:
    with connection() as conn:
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
        if "stock_date" not in ocols:
            conn.execute("ALTER TABLE orders ADD COLUMN stock_date TEXT")
        if "dish_names" not in ocols:
            conn.execute("ALTER TABLE orders ADD COLUMN dish_names TEXT")
        if "agent_run_id" not in ocols:
            conn.execute("ALTER TABLE orders ADD COLUMN agent_run_id TEXT")
        if "use_by" not in {r["name"] for r in conn.execute("PRAGMA table_info(inventory)")}:
            conn.execute("ALTER TABLE inventory ADD COLUMN use_by TEXT")
        conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS agent_order ON orders(agent_run_id)")
        conn.execute("CREATE INDEX IF NOT EXISTS stock_by_user ON inventory(user_id, status, closed_date)")
        conn.execute("CREATE INDEX IF NOT EXISTS spending ON orders(user_id, status, confirmed_at)")
        cols = {r["name"] for r in conn.execute("PRAGMA table_info(profiles)")}
        if "weekly_budget" not in cols:  # 旧版数据库升级
            conn.execute(
                f"ALTER TABLE profiles ADD COLUMN weekly_budget INTEGER NOT NULL DEFAULT {DEFAULT_WEEKLY_BUDGET}"
            )


# ---------------- 档案 ----------------
def save_profile(user_id: str, allergens: list[str], weekly_budget: int = DEFAULT_WEEKLY_BUDGET) -> None:
    with connection() as conn:
        conn.execute(
            "INSERT INTO profiles(user_id, allergens, weekly_budget) VALUES(?, ?, ?) "
            "ON CONFLICT(user_id) DO UPDATE SET allergens = excluded.allergens, weekly_budget = excluded.weekly_budget",
            (user_id, json.dumps(allergens, ensure_ascii=False), weekly_budget),
        )


def load_profile(user_id: str) -> dict:
    with connection() as conn:
        row = conn.execute("SELECT * FROM profiles WHERE user_id = ?", (user_id,)).fetchone()
    if not row:
        return {"user_id": user_id, "allergens": [], "weekly_budget": DEFAULT_WEEKLY_BUDGET}
    return {
        "user_id": user_id,
        "allergens": catalog.normalize_allergens(json.loads(row["allergens"])),
        "weekly_budget": row["weekly_budget"],
    }


def load_allergens(user_id: str) -> list[str]:
    return load_profile(user_id)["allergens"]


# ---------------- 库存 ----------------
def add_inventory(user_id: str, items: list[dict], source: str) -> list[int]:
    now = datetime.now().isoformat(timespec="seconds")
    ids = []
    with connection() as conn:
        for it in items:
            cur = conn.execute(
                "INSERT INTO inventory(user_id, name, category, storage, opened, opened_date, purchase_date, "
                "source, confidence, created_at, use_by) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                (
                    user_id,
                    it["name"],
                    it["category"],
                    it["storage"],
                    int(it["opened"]),
                    _iso(it.get("opened_date")),
                    _iso(it["purchase_date"]),
                    source,
                    it.get("confidence"),
                    now,
                    _iso(it.get("use_by")),
                ),
            )
            ids.append(cur.lastrowid)
    return ids


def list_inventory(user_id: str, status: str | None = "in_stock") -> list[dict]:
    sql, args = "SELECT * FROM inventory WHERE user_id = ?", [user_id]
    if status:
        sql += " AND status = ?"
        args.append(status)
    with connection() as conn:
        return [dict(r) for r in conn.execute(sql + " ORDER BY id", args)]


def close_inventory(user_id: str, item_id: int, status: str, when: date) -> dict | None:
    """标记“已用完 / 已扔掉”。扔掉的同时写一条 discard_events（以后训练模型的真实标签）。"""
    with transaction() as conn:
        row = conn.execute(
            "SELECT * FROM inventory WHERE id = ? AND user_id = ? AND status = 'in_stock'", (item_id, user_id)
        ).fetchone()
        if row is None:
            return None
        if when.isoformat() < (row["opened_date"] or row["purchase_date"]):
            raise ValueError("处理日期不能早于购买或开封日期。")
        conn.execute(
            "UPDATE inventory SET status = ?, closed_date = ? WHERE id = ?",
            (status, when.isoformat(), item_id),
        )
        if status == "discarded":
            conn.execute(
                "INSERT INTO discard_events(user_id, name, category, storage, opened, purchase_date, discard_date) "
                "VALUES(?,?,?,?,?,?,?)",
                (
                    user_id,
                    row["name"],
                    row["category"],
                    row["storage"],
                    row["opened"],
                    row["purchase_date"],
                    when.isoformat(),
                ),
            )
    return {**dict(row), "status": status, "closed_date": when.isoformat()}


def open_inventory(user_id: str, item_id: int, opened_date: date) -> bool:
    with transaction() as conn:
        row = conn.execute(
            "SELECT * FROM inventory WHERE user_id = ? AND id = ? AND status = 'in_stock' AND opened = 0",
            (user_id, item_id),
        ).fetchone()
        if not row:
            return False
        if opened_date.isoformat() < row["purchase_date"]:
            raise ValueError("开封日期不能早于购买日期。")
        conn.execute(
            "UPDATE inventory SET opened = 1, opened_date = ? WHERE id = ?",
            (opened_date.isoformat(), item_id),
        )
    return True


def closed_between(user_id: str, start: date, end: date) -> list[dict]:
    """[start, end) 之间被用完 / 扔掉的食材。"""
    with connection() as conn:
        return [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM inventory WHERE user_id = ? AND status IN ('used', 'discarded') "
                "AND closed_date >= ? AND closed_date < ? ORDER BY closed_date",
                (user_id, start.isoformat(), end.isoformat()),
            )
        ]


def clear_inventory(user_id: str) -> int:
    with connection() as conn:
        return conn.execute(
            "DELETE FROM inventory WHERE user_id = ? AND status = 'in_stock'", (user_id,)
        ).rowcount


# ---------------- 下单 ----------------
def save_order(order: dict) -> None:
    cols = list(order.keys())
    vals = [
        json.dumps(v, ensure_ascii=False) if k in {"items", "dish_names"} and v is not None else v
        for k, v in order.items()
    ]
    with connection() as conn:
        updates = ",".join(f"{col} = excluded.{col}" for col in cols if col != "id")
        conn.execute(
            f"INSERT INTO orders({','.join(cols)}) VALUES({','.join('?' * len(cols))}) "
            f"ON CONFLICT(id) DO UPDATE SET {updates}",
            vals,
        )


def load_order(order_id: str) -> dict | None:
    with connection() as conn:
        row = conn.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
    return _order(row) if row else None


def agent_order_id(run_id: str, user_id: str) -> str | None:
    with connection() as conn:
        row = conn.execute(
            "SELECT id FROM orders WHERE agent_run_id = ? AND user_id = ?", (run_id, user_id)
        ).fetchone()
    return row["id"] if row else None


def list_orders(user_id: str) -> list[dict]:
    with connection() as conn:
        return [
            _order(r)
            for r in conn.execute(
                "SELECT * FROM orders WHERE user_id = ? ORDER BY created_at DESC, rowid DESC", (user_id,)
            )
        ]


def spent_since(user_id: str, since: str) -> int:
    with connection() as conn:
        row = conn.execute(
            "SELECT COALESCE(SUM(total), 0) AS s FROM orders WHERE user_id = ? AND status IN ('confirmed','delivered') "
            "AND confirmed_at >= ?",
            (user_id, since),
        ).fetchone()
    return int(row["s"])


def _order(row) -> dict:
    d = dict(row)
    d["items"] = json.loads(d["items"])
    if d.get("dish_names") is not None:
        d["dish_names"] = json.loads(d["dish_names"])
    return d


def _iso(v):
    return v.isoformat() if hasattr(v, "isoformat") else v
