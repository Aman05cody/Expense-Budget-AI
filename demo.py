"""Shift the bundled statement into the latest three completed months on first run."""

from datetime import date

import pandas as pd

import db
from analytics import category_totals
from data_utils import read_statement


def load_demo():
    source = db.ROOT / "data" / "demo_statement.csv"
    rows = read_statement(source.name, source.read_bytes()).rows
    last = max(pd.Period(r["date"], freq="M") for r in rows)
    offset = pd.Period(date.today(), freq="M").ordinal - 1 - last.ordinal
    for row in rows:
        day = pd.Timestamp(row["date"]) + pd.DateOffset(months=offset)
        row["date"] = day.date().isoformat()
    frame = pd.DataFrame(rows)
    frame["date"] = pd.to_datetime(frame.date)
    budgets = []
    ratios = {
        "Food": 0.95,
        "Travel": 0.75,
        "Shopping": 1.08,
        "Bills": 0.86,
        "Entertainment": 0.82,
        "Education": 0.60,
        "Health": 0.64,
        "Other": 0.70,
    }
    for month, part in frame.groupby(frame.date.dt.to_period("M")):
        spent = category_totals(part)
        for category, value in spent.items():
            limit = max(10000, round(value / ratios[category] / 10000) * 10000)
            budgets.append((str(month), category, int(limit)))
        budgets.append((str(month), "Overall", int(round(spent.sum() / 0.87 / 100000) * 100000)))
    db.seed_demo(rows, budgets)
