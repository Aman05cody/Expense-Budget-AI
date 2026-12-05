"""Small presentation helpers shared by the six Streamlit pages."""

from html import escape

import pandas as pd
import streamlit as st

from analytics import budget_state, category_totals, totals
from data_utils import inr
import db

STYLE = """
<style>
.block-container {max-width:1250px;padding-top:2.5rem;padding-bottom:4rem}
[data-testid="stSidebar"] {border-right:1px solid rgba(124,148,142,.22)}
[data-testid="stSidebar"] [data-testid="stSidebarUserContent"] {padding-top:1rem}
[data-testid="stSidebar"] [data-testid="stPageLink"] a {padding:.66rem .8rem;border-radius:.55rem}
[data-testid="stSidebar"] [data-testid="stPageLink"] a[aria-current="page"] {background:rgba(35,168,132,.16);font-weight:700}
[data-testid="stVerticalBlockBorderWrapper"] {border-radius:15px}
.stButton button,.stDownloadButton button,.stFormSubmitButton button {min-height:2.7rem}
.brand {display:flex;align-items:center;gap:11px;margin:0 0 1.7rem}
.brand-mark {display:grid;grid-template-columns:repeat(3,4px);gap:3px;align-items:end;
  justify-content:center;padding:10px;width:38px;height:38px;box-sizing:border-box;
  background:#165746;border-radius:11px;transform:rotate(-3deg)}
.brand-mark i {background:#BDEACF;border-radius:2px;width:4px}
.brand-mark i:nth-child(1){height:7px}.brand-mark i:nth-child(2){height:12px}.brand-mark i:nth-child(3){height:18px}
.brand b{font:700 1.05rem/1.1 system-ui;letter-spacing:-.04em}
.brand small{display:block;font:500 .75rem/1.5 system-ui;opacity:.72}
.page-heading {margin:.1rem 0 1.1rem}
.page-heading h1{padding:0;margin:0;font-size:clamp(2rem,3.1vw,3rem);line-height:1.13;letter-spacing:-.055em;font-weight:700}
.page-heading p{margin:.5rem 0 0;opacity:.73;font-size:1rem}
.cashflow{background:linear-gradient(110deg,#103D35,#195B49);color:#F1FFF7;border-radius:18px;
  display:grid;grid-template-columns:1.3fr 1fr 1fr;gap:20px;padding:28px 32px;margin:.15rem 0 .6rem}
.cashflow .metric+.metric{border-left:1px solid #ffffff38;padding-left:25px}
.cashflow .label,.cashflow .sub{color:#C4DDD2}.cashflow .label{font-size:.87rem;font-weight:600}
.cashflow strong{display:block;color:white;font-size:clamp(1.48rem,2.5vw,2.6rem);letter-spacing:-.06em;line-height:1.45}
.cashflow .main strong{color:#C2F6AE}.cashflow .sub{font-size:.78rem}
.panel-title{font-size:1.15rem;font-weight:680;letter-spacing:-.035em;margin:0}
.panel-caption{font-size:.86rem;opacity:.7;margin:2px 0 8px}
.rank-row{padding:.7rem 0 .4rem}.rank-head{display:flex;align-items:center;gap:8px}
.rank-head b{margin-left:auto}.dot{width:10px;height:10px;border-radius:50%;display:inline-block}
.track{width:100%;height:7px;border-radius:6px;background:rgba(130,148,139,.2);overflow:hidden;margin:9px 0}
.track i{display:block;height:100%;border-radius:6px}
.rank-note{font-size:.8rem;opacity:.7}
.budget-head{display:flex;justify-content:space-between;gap:.6rem;flex-wrap:wrap;font-weight:650}
.budget-status{font-size:.88rem;font-weight:650}.budget-alert{color:#BF3E4C;background:#FFF0F0;padding:.1rem .47rem;border-radius:5px}
.tip-amount{color:#17654A;background:#E0F5E8;border-radius:.45rem;padding:.18rem .48rem;font-size:.88rem;font-weight:700;display:inline-block}
@media(max-width:700px){.block-container{padding-top:2.8rem}.cashflow{grid-template-columns:1fr 1fr;padding:19px;gap:13px}
.cashflow .main{grid-column:1/-1}.cashflow .metric+.metric{padding:0;border:0}.cashflow .main strong{font-size:2.1rem}}
</style>
"""


def brand():
    st.markdown(
        '<div class="brand"><div class="brand-mark" aria-hidden="true"><i></i><i></i><i></i></div>'
        "<div><b>Expense Budget</b><small>AI Advisor</small></div></div>",
        unsafe_allow_html=True,
    )


def header(title, detail):
    st.markdown(
        f'<div class="page-heading"><h1>{escape(title)}</h1><p>{escape(detail)}</p></div>',
        unsafe_allow_html=True,
    )


def panel(title, detail=""):
    st.markdown(
        f'<div class="panel-title">{escape(title)}</div><div class="panel-caption">{escape(detail)}</div>',
        unsafe_allow_html=True,
    )


def hero(metrics):
    cards = "".join(
        f'<div class="metric {"main" if i == 0 else ""}"><div class="label">{escape(label)}</div>'
        f'<strong>{escape(value)}</strong><div class="sub">{escape(detail)}</div></div>'
        for i, (label, value, detail) in enumerate(metrics)
    )
    st.markdown(f'<div class="cashflow">{cards}</div>', unsafe_allow_html=True)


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
