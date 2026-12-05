"""Run with streamlit run app.py from this project folder."""

from datetime import date
import sqlite3

import pandas as pd
import streamlit as st
from dotenv import load_dotenv

import db
from demo import load_demo
from ui import STYLE, brand
from views import budgeting, dashboard, insights, reporting, upload

load_dotenv(db.ROOT / ".env")
st.set_page_config(
    page_title="Expense Budget AI Advisor", page_icon=":material/account_balance_wallet:", layout="wide"
)


@st.cache_resource
def prepare_database(path):
    # SQLite also guards the first seed across simultaneous app sessions.
    db.initialise()
    load_demo()
    return path


try:
    prepare_database(str(db.database_path()))
except (OSError, ValueError, sqlite3.Error) as exc:
    st.error(f"Could not open the local ledger. Check the database path and write permissions. {exc}")
    st.stop()

pages = [
    st.Page(dashboard.show, title="Dashboard", icon=":material/space_dashboard:", default=True),
    st.Page(upload.show, title="Upload", url_path="upload", icon=":material/post_add:"),
    st.Page(
        budgeting.show, title="Budget", url_path="budget", icon=":material/account_balance_wallet:"
    ),
    st.Page(
        insights.advisor_page, title="AI Advisor", url_path="advisor", icon=":material/auto_awesome:"
    ),
    st.Page(
        insights.prediction_page,
        title="Prediction",
        url_path="prediction",
        icon=":material/query_stats:",
    ),
    st.Page(reporting.show, title="Reports", url_path="reports", icon=":material/description:"),
]
route = st.navigation(pages, position="hidden")
st.markdown(STYLE, unsafe_allow_html=True)
with st.sidebar:
    brand()
    for page in pages:
        st.page_link(page, width="stretch")
    st.divider()
    names = {"demo": "Demo ledger", "personal": "My ledger"}
    ledger = st.selectbox("Workspace", list(names), format_func=names.get, key="ledger")
    frame = db.transactions(ledger)
    current = pd.Period(date.today(), freq="M")
    booked = sorted(set(frame.date.dt.to_period("M")), reverse=True)
    periods = sorted(
        set([current, *booked, *pd.period_range(end=current, periods=12, freq="M")]), reverse=True
    )
    default = max(booked) if ledger == "demo" and booked else current
    state_key = f"period_{ledger}"
    selected = st.selectbox(
        "Reporting month",
        periods,
        index=periods.index(default),
        format_func=lambda p: p.strftime("%B %Y"),
        key=state_key,
    )
    st.session_state["selected_month"] = str(selected)
    st.caption(
        "Sample transactions and budgets." if ledger == "demo" else "Your personal SQLite ledger."
    )
if message := st.session_state.pop("notice", None):
    st.success(message)
route.run()
