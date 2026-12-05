"""SQLite storage with separate personal and demo ledgers."""

import os
import sqlite3
from contextlib import contextmanager
from datetime import date
from pathlib import Path

import pandas as pd

from categorise import CATEGORIES, MODES

ROOT = Path(__file__).resolve().parent
LEDGERS = ("demo", "personal")


def database_path():
    return Path(os.getenv("EXPENSE_DB_PATH") or ROOT / "data" / "expenses.sqlite3").expanduser()


@contextmanager
def connection():
    path = database_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=15)
    try:
        with conn:
            yield conn
    finally:
        conn.close()


def _ledger(name):
    if name not in LEDGERS:
        raise ValueError("Choose a valid ledger.")
    return name


def initialise():
    with connection() as conn:
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS transactions (
          id INTEGER PRIMARY KEY, ledger TEXT NOT NULL, date TEXT NOT NULL,
          description TEXT NOT NULL, amount_paise INTEGER NOT NULL CHECK(amount_paise > 0),
          kind TEXT NOT NULL CHECK(kind IN ('Expense','Income')),
          category TEXT NOT NULL, mode TEXT NOT NULL, import_key TEXT,
          UNIQUE(ledger, import_key)
        );
        CREATE INDEX IF NOT EXISTS tx_period ON transactions(ledger, date);
        CREATE TABLE IF NOT EXISTS budgets (
          ledger TEXT NOT NULL, month TEXT NOT NULL, category TEXT NOT NULL,
          limit_paise INTEGER NOT NULL CHECK(limit_paise > 0),
          PRIMARY KEY(ledger, month, category)
        );
        CREATE TABLE IF NOT EXISTS settings (name TEXT PRIMARY KEY, value TEXT);
        """)


def _insert(conn, ledger, rows):
    values = []
    for row in rows:
        day = date.fromisoformat(str(row["date"])[:10]).isoformat()
        desc = str(row["description"]).strip()
        amount = int(row["amount_paise"])
        kind, mode = row["kind"], row["mode"]
        category = "Income" if kind == "Income" else row["category"]
        if (
            not desc
            or len(desc) > 1000
            or not 0 < amount <= 10**14
            or kind not in ("Income", "Expense")
            or mode not in MODES
            or (kind == "Expense" and category not in CATEGORIES)
        ):
            raise ValueError("Check the date, description, positive amount, category and payment mode.")
        values.append((ledger, day, desc, amount, kind, category, mode, row.get("import_key")))
    old = conn.total_changes
    conn.executemany(
        """
        INSERT INTO transactions(ledger,date,description,amount_paise,kind,category,mode,import_key)
        VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(ledger,import_key) DO NOTHING
        """,
        values,
    )
    return conn.total_changes - old


def add_transactions(ledger, rows):
    with connection() as conn:
        return _insert(conn, _ledger(ledger), rows)


def seed_demo(rows, budgets):
    with connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        if conn.execute("SELECT 1 FROM settings WHERE name='demo_seeded'").fetchone():
            return
        _insert(conn, "demo", rows)
        conn.executemany("INSERT INTO budgets VALUES('demo',?,?,?)", budgets)
        conn.execute("INSERT INTO settings VALUES('demo_seeded','1')")


def transactions(ledger):
    with connection() as conn:
        frame = pd.read_sql_query(
            """
            SELECT id,date,description,kind,category,mode,amount_paise FROM transactions
            WHERE ledger=? ORDER BY date DESC,id DESC
            """,
            conn,
            params=(_ledger(ledger),),
        )
    frame["date"] = pd.to_datetime(frame["date"])
    return frame


def update_categories(ledger, changes):
    if any(category not in CATEGORIES for _, category in changes):
        raise ValueError("Choose one of the eight expense categories.")
    with connection() as conn:
        conn.executemany(
            "UPDATE transactions SET category=? WHERE ledger=? AND id=? AND kind='Expense'",
            [(cat, _ledger(ledger), int(row_id)) for row_id, cat in changes],
        )


def get_budgets(ledger, month):
    with connection() as conn:
        return dict(
            conn.execute(
                "SELECT category,limit_paise FROM budgets WHERE ledger=? AND month=?",
                (_ledger(ledger), str(month)),
            )
        )


def save_budgets(ledger, month, amounts):
    ledger = _ledger(ledger)
    if any(k not in ("Overall", *CATEGORIES) or not 0 <= v <= 10**14 for k, v in amounts.items()):
        raise ValueError("Check your budget limits.")
    with connection() as conn:
        for category, value in amounts.items():
            key = (ledger, str(month), category)
            if value:
                conn.execute(
                    """INSERT INTO budgets VALUES(?,?,?,?)
                    ON CONFLICT(ledger,month,category) DO UPDATE SET limit_paise=excluded.limit_paise""",
                    (*key, int(value)),
                )
            else:
                conn.execute("DELETE FROM budgets WHERE ledger=? AND month=? AND category=?", key)
