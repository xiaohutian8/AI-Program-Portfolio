"""C4 数据存储：用户档案（过敏原）和冰箱记录。

为了让组员不装 Docker 也能跑，默认用 SQLite；要换成课程的 MariaDB，
把 get_conn() 换成 pymysql 连接即可（表结构相同）。
"""
import json
import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent.parent / "data" / "fridge.db"


def get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    with get_conn() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS profiles (
                user_id   TEXT PRIMARY KEY,
                allergens TEXT NOT NULL DEFAULT '[]'
            );
            -- 用户“扔掉了”的记录：这是剩余天数模型以后的真实标签 y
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
            """
        )


def save_profile(user_id: str, allergens: list[str]) -> None:
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO profiles(user_id, allergens) VALUES(?, ?) "
            "ON CONFLICT(user_id) DO UPDATE SET allergens = excluded.allergens",
            (user_id, json.dumps(allergens, ensure_ascii=False)),
        )


def load_allergens(user_id: str) -> list[str]:
    with get_conn() as conn:
        row = conn.execute("SELECT allergens FROM profiles WHERE user_id = ?", (user_id,)).fetchone()
    return json.loads(row["allergens"]) if row else []
