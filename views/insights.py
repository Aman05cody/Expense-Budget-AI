"""Saving tips and forecast controls."""

from html import escape

import streamlit as st

import db
from advisor import get_tips, provider_name
from analytics import forecast, training_months
from data_utils import inr
from ui import header, hero, selection


def advisor_page():
    ledger, month = selection()
    frame = db.transactions(ledger)
    header("AI Advisor")
    with st.container(border=True, key="advisor-panel"):
        st.html(
            '<div class="advisor-brief"><div class="panel-title">Your saving opportunities</div>'
            f'<div class="panel-caption">Review period · {(month - 2).strftime("%b %Y")} – {month.strftime("%b %Y")}</div></div>'
        )
        st.caption(
            f"With a {provider_name().title()} key, this sends monthly category totals and saving scenarios "
            "when you click. Descriptions and uploaded statements stay on this computer. Local tips work offline."
        )
        if st.button("Get Saving Tips", type="primary", icon=":material/auto_awesome:"):
            with st.spinner("Preparing your tips…"):
                result = get_tips(frame, month)
                st.session_state[f"advice_{ledger}"] = (str(month), result)
    saved = st.session_state.get(f"advice_{ledger}")
    if not saved or saved[0] != str(month):
        return
    tips, source = saved[1]
    st.caption(source)
    if tips:
        st.caption(
            "Each amount is a possible monthly saving at the suggested reduction. Ideas for the same category overlap."
        )
    for t in tips:
        with st.container(border=True):
            st.caption(t["category"])
            st.subheader(t["title"])
            st.write(t["action"])
            st.caption(t["evidence"])
            st.markdown(
                f'<span class="tip-amount">Potential saving · {escape(inr(t["estimate"]))}/month</span>',
                unsafe_allow_html=True,
            )
            st.caption(f"{t['rate']:.0%} × {inr(t['baseline'])} average recorded monthly spend")


def prediction_page():
    ledger, month = selection()
    frame = db.transactions(ledger)
    window = training_months(month)
    header("Spending forecast", f"Estimates for {(month + 1).strftime('%B %Y')}.")
    method = (
        st.segmented_control(
            "Forecast method",
            ["Three-month average", "Linear regression"],
            default="Three-month average",
        )
        or "Three-month average"
    )
    st.caption(
        f"Uses {window[0].strftime('%B %Y')} – {window[-1].strftime('%B %Y')}. "
        "The current calendar month is excluded from training while it is in progress."
    )
    try:
        result = forecast(frame, month, method)
    except ValueError as exc:
        st.info(str(exc))
        return
    target = result["target"]
    hero(
        [
            ("Predicted spending", inr(result["predicted"]), target.strftime("%B %Y")),
            ("Monthly income assumption", inr(result["income"]), "Three-month average income"),
            (
                "Year-end net savings",
                inr(result["year_end"]) if result["year_end"] is not None else "—",
                f"Through December {target.year}",
            ),
        ]
    )
    table = result["table"].copy()
    for name in ("Three-month average", "Linear regression"):
        table[name] = table[name].map(inr)
    with st.container(border=True, key="forecast-table"):
        st.subheader("Category forecast")
        st.dataframe(table, hide_index=True, width="stretch")
    with st.expander("How these estimates work", expanded=True):
        st.write(
            "The average uses each category's total across three completed calendar months. "
            "Linear regression fits a straight line through those three monthly totals and projects it to the target month. "
            "A negative category forecast is set to zero."
        )
        if result["year_end"] is None:
            st.info("Add recorded income to estimate year-end savings.")
        else:
            st.write(
                f"Year-end net savings = {inr(result['actual_net'])} recorded net savings in {target.year} "
                f"through the training cutoff + {result['remaining']} remaining months × "
                f"({inr(result['income'])} income − {inr(result['predicted'])} spending)."
            )
        st.caption(
            "Months with no records are unknown. A recorded month is assumed to have complete data. "
            "Year-end savings use recorded history and a constant future monthly pace. No opening bank balance is included."
        )
