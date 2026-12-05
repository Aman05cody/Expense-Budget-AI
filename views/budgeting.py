"""Set and track monthly limits in the active ledger."""

import streamlit as st

import db
from analytics import budget_state, category_totals, month_of, totals
from categorise import CATEGORIES
from charts import COLORS
from data_utils import inr, paise
from ui import header, publish_notice, selection, hero


def _progress(cat, spent, limit):
    state = budget_state(spent, limit)
    share = spent / limit if limit else 0
    alert = state in ("Over budget", "Limit reached", "Near limit")
    shade = "#CB485A" if alert else COLORS.get(cat, "#269C7B")
    tag = (
        "budget-status budget-alert"
        if alert
        else "budget-status budget-ok"
        if limit
        else "budget-status"
    )
    remaining = limit - spent
    detail = (
        f"{inr(abs(remaining))} {'over budget' if remaining < 0 else 'left'}"
        if limit
        else "Set a limit to track progress"
    )
    percent = f" · {share:.0%} used" if limit else ""
    st.markdown(
        f'<div class="budget-head"><span>{cat}</span><span class="{tag}">{state}</span></div>'
        f'<div class="track"><i style="width:{min(share, 1):.1%};background:{shade}"></i></div>'
        f"<div>{inr(spent)} spent{(' of ' + inr(limit)) if limit else ''}</div>"
        f'<span class="rank-note">{detail}{percent}</span>',
        unsafe_allow_html=True,
    )


def show():
    ledger, month = selection()
    header("Monthly budget")
    part = month_of(db.transactions(ledger), month)
    budgets = db.get_budgets(ledger, month)
    used = totals(part)[0]
    cap = budgets.get("Overall", 0)
    remaining = cap - used
    hero(
        [
            (
                "Budget remaining",
                inr(remaining) if cap else "—",
                "Overall monthly limit minus spending" if cap else "Set an overall limit below",
            ),
            ("Monthly limit", inr(cap) if cap else "—", month.strftime("%B %Y")),
            (
                "Spending to date",
                inr(used),
                f"{used / cap:.0%} of monthly limit" if cap else "Recorded expenses",
            ),
        ]
    )
    with st.expander("Edit monthly and category limits", expanded=not bool(budgets)):
        with st.form(f"limits_{ledger}_{month}"):
            st.caption("Enter a limit in rupees. Set it to zero to remove it for this month.")
            amounts = {}
            cols = st.columns(2)
            for i, cat in enumerate(["Overall", *CATEGORIES]):
                amounts[cat] = paise(
                    cols[i % 2].number_input(
                        f"{cat} limit (₹)",
                        0.0,
                        1e12,
                        budgets.get(cat, 0) / 100,
                        step=100.0,
                        format="%.2f",
                        key=f"limit_{ledger}_{month}_{cat}",
                    )
                )
            if st.form_submit_button("Save limits", type="primary"):
                db.save_budgets(ledger, month, amounts)
                publish_notice(f"Budget limits saved for {month.strftime('%B %Y')}.")
    with st.container(border=True):
        _progress("Overall", totals(part)[0], budgets.get("Overall", 0))
    amounts = category_totals(part)
    st.subheader("Category budgets")
    cols = st.columns(2)
    for i, category in enumerate(CATEGORIES):
        with cols[i % 2].container(border=True):
            _progress(category, int(amounts[category]), budgets.get(category, 0))
    st.caption(
        "Red warnings start at 90% of a limit. Overall and category limits are tracked independently."
    )
