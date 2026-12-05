"""Monthly overview with cash flow, category mix and recent ledger activity."""

from html import escape

import pandas as pd
import streamlit as st

import db
from analytics import category_totals, history, month_of, totals
from charts import COLORS, category_chart, daily_chart, trend_chart
from data_utils import inr
from ui import alerts, budget_rows, header, hero, panel, plot, selection


def _category_mix(part, spend):
    panel("Spending mix", "Share of total expenses")
    if not spend:
        st.info("Add an expense to see its category share.")
        return
    values = category_totals(part).sort_values(ascending=False)
    plot(category_chart(part))
    rows = []
    for category, value in values[values > 0].head(3).items():
        rows.append(
            f'<div class="rank-row"><span class="cat-label"><i class="cat-dot" style="background:{COLORS[category]}"></i>'
            f"{category}</span><span><strong>{inr(value)}</strong>"
            f'<span class="legend-note">{value / spend:.0%}</span></span></div>'
        )
    st.html('<div aria-label="Top spending categories">' + "".join(rows) + "</div>")
    with st.expander("All category totals"):
        for category, value in values.items():
            st.text(f"{category}  ·  {inr(value)}")


def _recent(part):
    panel("Recent transactions", "Latest entries in the reporting month")
    rows = []
    for item in part.head(5).itertuples():
        sign = "+" if item.kind == "Income" else "−"
        rows.append(
            f'<div class="ledger-row"><div><div class="row-name">{escape(item.description)}</div>'
            f'<div class="row-meta">{item.date:%d %b} · {escape(item.category)} · {escape(item.mode)}</div></div>'
            f'<span class="row-money">{sign}{inr(item.amount_paise)}</span></div>'
        )
    st.html('<div class="ledger-rows">' + "".join(rows) + "</div>")
    st.page_link(
        st.session_state["_routes"]["reports"],
        label="View all transactions",
        icon=":material/arrow_forward:",
    )


def show():
    ledger, month = selection()
    frame = db.transactions(ledger)
    part = month_of(frame, month)
    prev = month_of(frame, month - 1)
    spend, income, net = totals(part)
    previous = totals(prev)[0]
    change = (
        f"{(spend - previous) / previous:+.1%} vs previous month"
        if previous
        else "No prior-month baseline"
    )
    budget_data = budget_rows(ledger, month, part)
    alert_count = sum(status != "On track" for _, _, _, status in budget_data)
    header("Financial overview", action=("Add transaction", "upload", ":material/add:"), budget_alerts=alert_count)
    monthly = history(frame, pd.period_range(end=month, periods=3, freq="M"))
    trends = {
        idx: [(r.month, getattr(r, col) if r.recorded else None) for r in monthly.itertuples()]
        for idx, col in ((1, "income"), (2, "spending"))
    }
    hero(
        [
            (
                "Net savings",
                inr(net),
                f"{net / income:.1%} of income saved"
                if income and net >= 0
                else "Income minus spending",
            ),
            ("Total income", inr(income), f"{(part.kind == 'Income').sum()} income entries"),
            ("Total spending", inr(spend), change),
        ],
        trends=trends,
    )
    if part.empty:
        st.info("Add a statement or your first transaction to start this month's overview.")
        return
    left, right = st.columns([1.55, 1], gap="medium")
    with left.container(border=True, key="activity-card"):
        panel("Cash flow", month.strftime("%B %Y"))
        period = st.segmented_control(
            "Cash flow view",
            ["Daily spending", "Monthly trend"],
            default="Daily spending",
            selection_mode="single",
            label_visibility="collapsed",
        )
        if period == "Monthly trend":
            plot(trend_chart(frame, month))
            st.caption("Income and spending across the last six calendar months.")
        else:
            plot(daily_chart(part, month))
            if spend:
                expenses = part[part.kind == "Expense"]
                daily = expenses.groupby(expenses.date.dt.date).amount_paise.sum()
                peak = daily.idxmax()
                st.caption(f"Highest spending day · {peak:%d %b} · {inr(daily.loc[peak])}")
    with right.container(border=True, key="category-card"):
        _category_mix(part, spend)
    low_left, low_right = st.columns([1.55, 1], gap="medium")
    with low_left.container(border=True, key="recent-card"):
        _recent(part)
    with low_right.container(border=True, key="budget-card"):
        st.html('<div id="budget-watch" class="panel-title">Budget watch</div>'
                '<div class="panel-caption">Monthly limits and warnings</div>')
        limits = {c: (v, lim) for c, v, lim, _ in budget_data}
        if "Overall" in limits:
            used, cap = limits["Overall"]
            share = used / cap
            st.html(
                f'<div class="budget-head"><span>Overall spending</span><b>{share:.0%}</b></div>'
                f'<div class="track"><i style="width:{min(share, 1):.1%};background:{"#cb4157" if share >= 0.9 else "#4865e5"}"></i></div>'
                f'<div class="small-note">{inr(used)} of {inr(cap)}</div>'
            )
        if limits:
            alerts(ledger, month, part)
            if all(used < limit * 0.9 for used, limit in limits.values()):
                st.caption("All set limits are below 90% usage.")
        else:
            st.caption("Set a monthly limit to track remaining budget.")
        st.page_link(
            st.session_state["_routes"]["budget"],
            label="Manage budgets",
            icon=":material/arrow_forward:",
        )
