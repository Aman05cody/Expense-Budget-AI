"""Monthly summaries and three-month spending forecasts. All money is in paise."""

from datetime import date

import numpy as np
import pandas as pd
from sklearn.linear_model import LinearRegression

from categorise import CATEGORIES


def month_of(frame, month):
    return frame[frame.date.dt.to_period("M") == month]


def category_totals(frame):
    expenses = frame[frame.kind == "Expense"]
    return (
        expenses.groupby("category")
        .amount_paise.sum()
        .reindex(CATEGORIES, fill_value=0)
        .astype("int64")
    )


def totals(frame):
    grouped = frame.groupby("kind").amount_paise.sum()
    spend, income = int(grouped.get("Expense", 0)), int(grouped.get("Income", 0))
    return spend, income, income - spend


def history(frame, months):
    return pd.DataFrame(
        [
            dict(month=str(m), spending=s, income=i, savings=n, recorded=not part.empty)
            for m in months
            for part in [month_of(frame, m)]
            for s, i, n in [totals(part)]
        ]
    )


def budget_state(spent, limit):
    if not limit:
        return "No limit"
    if spent > limit:
        return "Over budget"
    if spent == limit:
        return "Limit reached"
    return "Near limit" if spent * 100 >= limit * 90 else "On track"


def training_months(as_of, today=None):
    current = pd.Period(today or date.today(), freq="M")
    end = min(as_of, current - 1)
    return pd.period_range(end=end, periods=3, freq="M")


def forecast(frame, as_of, method="Three-month average", today=None):
    months = training_months(as_of, today)
    slices = [month_of(frame, m) for m in months]
    missing = [str(m) for m, part in zip(months, slices) if part.empty]
    if missing:
        raise ValueError(
            "Add transactions for " + ", ".join(missing) + " to complete the three-month window."
        )
    values = np.stack([category_totals(part).to_numpy() for part in slices])
    average = values.mean(axis=0)
    target = as_of + 1
    target_index = target.ordinal - months[0].ordinal
    reg = LinearRegression().fit(np.arange(3).reshape(-1, 1), values)
    trend = np.maximum(reg.predict([[target_index]])[0], 0)
    table = pd.DataFrame(
        {
            "Category": CATEGORIES,
            "Three-month average": np.rint(average).astype(int),
            "Linear regression": np.rint(trend).astype(int),
        }
    )
    predicted = int(table[method].sum())
    income = int(round(np.mean([totals(part)[1] for part in slices])))
    # Carry the chosen monthly pace to December of the target year.
    jan = pd.Period(f"{target.year}-01", freq="M")
    dec = jan + 11
    closed = months[-1]
    actual = frame[(frame.date.dt.to_period("M") >= jan) & (frame.date.dt.to_period("M") <= closed)]
    actual_net = totals(actual)[2]
    periods_left = dec.ordinal - max(closed.ordinal, jan.ordinal - 1)
    return dict(
        table=table,
        predicted=predicted,
        income=income,
        months=months,
        target=target,
        actual_net=actual_net,
        remaining=periods_left,
        year_end=actual_net + periods_left * (income - predicted) if income else None,
    )
