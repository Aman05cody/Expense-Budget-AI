"""Small presentation helpers shared by the six Streamlit pages."""

from base64 import b64encode
from functools import lru_cache
from html import escape

import pandas as pd
import streamlit as st

from analytics import budget_state, category_totals, totals
from data_utils import inr
import db


@lru_cache(maxsize=1)
def stylesheet():
    root = db.ROOT / "assets"
    css = (root / "theme.css").read_text(encoding="utf-8")
    font = b64encode((root / "display.woff2").read_bytes()).decode("ascii")
    return "<style>" + css.replace("FONT_DATA", font) + "</style>"


def brand():
    st.html(
        '<div class="brand"><span class="brand-art" aria-hidden="true"><i></i><i></i><i></i></span>'
        "<span><b>Expense Budget</b><small>AI Advisor</small></span></div>"
    )


def header(title, detail="", *, action=None, budget_alerts=0):
    ledger, month = selection()
    name = "Demo ledger" if ledger == "demo" else "My ledger"
    badge = ""
    if budget_alerts:
        label = "budget alert" if budget_alerts == 1 else "budget alerts"
        badge = f'<a class="budget-jump" href="#budget-watch">{budget_alerts} {label}</a>'
    markup = (
        f'<div class="page-heading"><div class="context"><i aria-hidden="true"></i>{name}'
        f'<span class="sep">/</span>{month.strftime("%B %Y")}{badge}</div><h1>{escape(title)}</h1>'
        + (f"<p>{escape(detail)}</p>" if detail else "")
        + "</div>"
    )
    if action:
        left, right = st.columns([4, 1.35], vertical_alignment="center")
        left.html(markup)
        with right.container(key="add-transaction"):
            label, path, icon = action
            if st.button(label, icon=icon):
                st.session_state["_open_manual_entry"] = True
                st.switch_page(st.session_state["_routes"][path])
    else:
        st.html(markup)


def panel(title, detail=""):
    st.html(
        f'<div class="panel-title">{escape(title)}</div>'
        + (f'<div class="panel-caption">{escape(detail)}</div>' if detail else "")
    )


def hero(metrics, trends=None):
    cards = []
    for i, (label, value, detail) in enumerate(metrics):
        role = ("main", "income", "expense")[i]
        art = '<span aria-hidden="true" class="coin-art"></span>' if i == 0 else ""
        mini = ""
        if trends and i in trends:
            series = trends[i]
            nonzero = max((amount or 0 for _, amount in series), default=0)
            if nonzero:
                bars = []
                for month_label, amount in series:
                    percent = 100 * amount / nonzero if amount is not None else 0
                    note = inr(amount) if amount is not None else "No entries"
                    bars.append(
                        f'<i style="height:{max(4, percent):.1f}%" title="{month_label}: {note}"></i>'
                    )
                mini = (
                    '<div class="mini-trend"><span>'
                    + "".join(bars)
                    + "</span><small>3 months</small></div>"
                )
        cards.append(
            f'<div class="ledger-kpi {role}">{art}<div class="kpi-top">'
            f'<span class="stat-icon" aria-hidden="true"><i></i></span>{escape(label)}</div>'
            f'<strong class="kpi-amount">{escape(value)}</strong><span class="kpi-detail">{escape(detail)}</span>{mini}</div>'
        )
    st.html('<div class="ledger-kpis">' + "".join(cards) + "</div>")


def plot(fig):
    st.plotly_chart(fig, width="stretch", config={"displayModeBar": False, "responsive": True})


def selection():
    return st.session_state["ledger"], pd.Period(st.session_state["selected_month"], freq="M")


def expense_table(frame):
    data = frame[["date", "description", "kind", "category", "mode", "amount_paise"]].copy()
    data["amount_paise"] = data.amount_paise / 100
    data.columns = ["Date", "Description", "Type", "Category", "Payment mode", "Amount"]
    st.dataframe(
        data,
        hide_index=True,
        width="stretch",
        column_config={
            "Date": st.column_config.DateColumn(format="DD MMM YYYY"),
            "Amount": st.column_config.NumberColumn(format="₹ %.2f"),
        },
    )


def budget_rows(ledger, month, part):
    limits = db.get_budgets(ledger, month)
    amounts = {"Overall": totals(part)[0], **category_totals(part).to_dict()}
    return [(c, int(amounts[c]), lim, budget_state(amounts[c], lim)) for c, lim in limits.items()]


def alerts(ledger, month, part, show_month=False):
    hits = sorted(
        (entry for entry in budget_rows(ledger, month, part) if entry[3] != "On track"),
        key=lambda r: r[1] / r[2],
        reverse=True,
    )
    if hits:
        info = " · ".join(
            f"{category} {spent / limit:.0%} ({inr(spent)} of {inr(limit)})"
            for category, spent, limit, _ in hits
        )
        label = f"Budget alert ({month.strftime('%B %Y')})" if show_month else "Budget alert"
        st.error(label + " — " + info, icon=":material/notifications_active:")


def publish_notice(message):
    st.session_state["notice"] = message
    st.rerun()
