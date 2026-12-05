"""Overview of the selected month's cash flow and spending mix."""

import streamlit as st

import db
from analytics import category_totals, month_of, totals
from charts import COLORS, category_chart, daily_chart, trend_chart
from data_utils import inr
from ui import alerts, header, hero, panel, plot, selection


def show():
    ledger, month = selection()
    frame = db.transactions(ledger)
    part = month_of(frame, month)
    prev = month_of(frame, month - 1)
    spend, income, net = totals(part)
    header("Dashboard", f"Your spending overview for {month.strftime('%B %Y')}.")
    previous = totals(prev)[0]
    change = (
        f"{(spend - previous) / previous:+.1%} vs previous month"
        if previous
        else "No previous spending baseline"
    )
    hero(
        [
            ("Total spending", inr(spend), change),
            ("Total income", inr(income), f"{(part.kind == 'Income').sum()} income entries"),
            (
                "Net savings",
                inr(net),
                f"{net / income:.1%} of income" if income else "Income minus spending",
            ),
        ]
    )
    if part.empty:
        st.info("This month has no transactions. Open Upload to add a statement or your first entry.")
        return
    alerts(ledger, month, part)
    left, right = st.columns([1, 1], gap="medium")
    with left.container(border=True):
        panel("Spending mix", "Share of spending by category")
        if spend:
            plot(category_chart(part))
        else:
            st.info("Add an expense to see the spending mix.")
    with right.container(border=True):
        panel("Top spending categories", "The three largest shares this month")
        values = category_totals(part).sort_values(ascending=False)
        for category, value in values[values > 0].head(3).items():
            share = value / spend
            st.markdown(
                f'<div class="rank-row"><div class="rank-head"><i class="dot" style="background:{COLORS[category]}"></i>'
                f'{category}<b>{inr(value)}</b></div><div class="track"><i style="background:{COLORS[category]};'
                f'width:{share:.1%}"></i></div><span class="rank-note">{share:.1%} of spending</span></div>',
                unsafe_allow_html=True,
            )
        if not spend:
            st.caption("No expenses recorded.")
    with st.expander("All category totals"):
        for category, value in values.items():
            st.text(f"{category}  ·  {inr(value)}")
    with st.container(border=True):
        panel("Daily spending", month.strftime("%B %Y"))
        plot(daily_chart(part, month))
    with st.container(border=True):
        panel("Month-on-month comparison", "Income and spending across the last six calendar months")
        plot(trend_chart(frame, month))
