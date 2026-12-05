"""Search, correct and export the active ledger."""

import hashlib

import pandas as pd
import streamlit as st

import db
from advisor import scenarios
from analytics import forecast, month_of, totals
from categorise import CATEGORIES, MODES
from data_utils import inr
from reports import excel_report, pdf_report
from ui import budget_rows, expense_table, header, hero, publish_notice, selection


def _extras(ledger, frame, month):
    budget = [
        {
            "Month": str(month),
            "Limit for": c,
            "Spent (INR)": spent / 100,
            "Limit (INR)": lim / 100,
            "Status": status,
        }
        for c, spent, lim, status in budget_rows(ledger, month, month_of(frame, month))
    ]
    out = {
        "Budget": pd.DataFrame(budget)
        if budget
        else pd.DataFrame({"Month": [str(month)], "Status": ["No limits set"]})
    }
    try:
        f = forecast(frame, month)
        t = f["table"].copy()
        t.insert(0, "Forecast month", str(f["target"]))
        for col in ("Three-month average", "Linear regression"):
            t[col + " (INR)"] = t.pop(col) / 100
        out["Forecast"] = t
        data = {
            "Target year": [f["target"].year],
            "Monthly spending (INR)": [f["predicted"] / 100],
            "Monthly income (INR)": [f["income"] / 100],
            "Projected months": [f["remaining"]],
            "Year-end net savings (INR)": [
                f["year_end"] / 100 if f["year_end"] is not None else "Income needed"
            ],
        }
        out["Year-end estimate"] = pd.DataFrame(data)
    except ValueError as exc:
        out["Forecast"] = pd.DataFrame({"Forecast month": [str(month + 1)], "Status": [str(exc)]})
    saved = st.session_state.get(f"advice_{ledger}")
    tips = saved[1][0] if saved and saved[0] == str(month) else scenarios(frame, month)[0]
    out["Saving tips"] = pd.DataFrame(
        [
            {
                "Through": str(month),
                "Category": t["category"],
                "Saving idea": t["action"] + " " + t["evidence"],
                "Potential / month (INR)": t["estimate"] / 100,
            }
            for t in tips
        ],
        columns=["Through", "Category", "Saving idea", "Potential / month (INR)"],
    )
    return out


def _correct(frame, ledger, month):
    expenses = frame[frame.kind == "Expense"]
    if expenses.empty:
        return
    with st.expander("Correct saved categories"):
        st.caption("Choose a category and save your changes to update the dashboard and reports.")
        view = expenses[["id", "date", "description", "amount_paise", "category"]].copy()
        view["amount_paise"] = view.amount_paise / 100
        view.columns = ["ID", "Date", "Description", "Amount", "Category"]
        version = hashlib.sha256(
            pd.util.hash_pandas_object(view, index=False).values.tobytes()
        ).hexdigest()
        edited = st.data_editor(
            view,
            hide_index=True,
            key=f"category_fix_{ledger}_{month}_{version}",
            width="stretch",
            disabled=["ID", "Date", "Description", "Amount"],
            column_config={
                "ID": None,
                "Category": st.column_config.SelectboxColumn(options=list(CATEGORIES), required=True),
                "Amount": st.column_config.NumberColumn(format="₹ %.2f"),
            },
        )
        if st.button("Save category changes", key="save_categories"):
            changes = [
                (r.ID, r.Category)
                for idx, r in edited.iterrows()
                if r.Category != view.at[idx, "Category"]
            ]
            db.update_categories(ledger, changes)
            st.session_state.pop(f"advice_{ledger}", None)
            publish_notice(f"Updated {len(changes)} expense categories.")


def show():
    ledger, month = selection()
    header("Transaction reports")
    frame = db.transactions(ledger)
    if frame.empty:
        st.info("Add a transaction on Upload to start your first report.")
        return
    with st.container(border=True, key="report-filter"):
        dates = st.date_input(
            "Date range",
            (month.start_time.date(), month.end_time.date()),
            min_value=min(frame.date.min().date(), month.start_time.date()),
            max_value=max(frame.date.max().date(), month.end_time.date()),
            format="DD/MM/YYYY",
            key=f"range_{ledger}_{month}",
        )
        search = st.text_input(
            "Search description", placeholder="Merchant or payment description", key=f"search_{ledger}"
        )
        a, b, c = st.columns(3)
        kinds = a.multiselect("Type", ["Expense", "Income"], key=f"kinds_{ledger}")
        cats = b.multiselect("Category", [*CATEGORIES, "Income"], key=f"cats_{ledger}")
        modes = c.multiselect("Payment mode", MODES, key=f"modes_{ledger}")
    if len(dates) != 2:
        st.info("Select both a start date and an end date.")
        return
    start, end = dates
    filtered = frame[frame.date.between(pd.Timestamp(start), pd.Timestamp(end))]
    for col, selected in [("kind", kinds), ("category", cats), ("mode", modes)]:
        if selected:
            filtered = filtered[filtered[col].isin(selected)]
    if search.strip():
        filtered = filtered[filtered.description.str.contains(search.strip(), case=False, regex=False)]
    period = f"{start:%d %b %Y} – {end:%d %b %Y}"
    filters = ["Demo ledger" if ledger == "demo" else "My ledger"]
    filters += [", ".join(group) for group in (kinds, cats, modes) if group]
    if search.strip():
        filters.append(f'Search "{search.strip()}"')
    if filtered.empty:
        st.info("No transactions match these filters.")
        return
    spend, income, net = totals(filtered)
    hero(
        [
            ("Net savings", inr(net), "Matching transactions"),
            ("Income", inr(income), f"{(filtered.kind == 'Income').sum()} credits"),
            ("Spending", inr(spend), f"{(filtered.kind == 'Expense').sum()} debits"),
        ]
    )
    st.subheader(f"Transactions ({len(filtered)})")
    expense_table(filtered)
    _correct(filtered, ledger, month)
    st.subheader("Download report")
    annex = st.checkbox(
        f"Include full-ledger budget, forecast and saving tips for {month.strftime('%B %Y')}"
    )
    if annex:
        st.caption(
            "These extra sections use the reporting month and its history, independently of the table filters. "
            "The year-end estimate uses the three-month average method."
        )
    extra = _extras(ledger, frame, month) if annex else None
    scope = " · ".join(filters)
    # Generate on request. Refuse to reuse an export after any selection or data change.
    selection_hash = hashlib.sha256(pd.util.hash_pandas_object(filtered, index=False).values.tobytes())
    selection_hash.update(
        repr(
            (period, scope, ledger, str(month), {k: v.to_dict() for k, v in (extra or {}).items()})
        ).encode()
    )
    signature = selection_hash.hexdigest()
    if st.button("Prepare downloads", icon=":material/file_export:"):
        with st.spinner("Preparing PDF and Excel…"):
            st.session_state["report_files"] = (
                signature,
                pdf_report(filtered, period, scope, extra),
                excel_report(filtered, period, scope, extra),
            )
    saved = st.session_state.get("report_files")
    if saved and saved[0] == signature:
        a, b = st.columns(2)
        name = f"{ledger}_{start}_{end}"
        a.download_button("Download PDF", saved[1], name + ".pdf", "application/pdf", width="stretch")
        b.download_button(
            "Download Excel",
            saved[2],
            name + ".xlsx",
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            width="stretch",
        )
