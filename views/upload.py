"""Preview statement imports and record individual payments."""

import hashlib
from datetime import date
from uuid import uuid4

import pandas as pd
import streamlit as st

import db
from analytics import month_of
from categorise import CATEGORIES, MODES, categorise
from data_utils import StatementError, paise, read_statement
from ui import alerts, header, publish_notice, selection


def _saved(ledger, rows, message):
    st.session_state[f"alert_months_{ledger}"] = sorted({str(r["date"])[:7] for r in rows})
    # Stored advisor results depend on amounts and categories.
    st.session_state.pop(f"advice_{ledger}", None)
    publish_notice(message)


def _manual(ledger):
    token_key = f"manual_token_{ledger}"
    token = st.session_state.setdefault(token_key, uuid4().hex)
    with st.form(f"manual_{ledger}", clear_on_submit=True):
        st.subheader("Manual entry")
        a, b = st.columns(2)
        day = a.date_input("Transaction date", date.today(), format="DD/MM/YYYY")
        kind = b.selectbox("Transaction type", ["Expense", "Income"])
        amount = a.number_input("Amount (₹)", min_value=0.0, max_value=1e12, step=1.0, format="%.2f")
        mode = b.selectbox("Payment mode", MODES)
        desc = st.text_input("Description", placeholder="e.g. Swiggy dinner", max_chars=1000)
        cat = st.selectbox(
            "Expense category",
            ["Auto-detect", *CATEGORIES],
            help="Income entries are recorded under Income.",
        )
        save = st.form_submit_button("Save transaction", type="primary")
    if save:
        if not desc.strip() or paise(amount) <= 0:
            st.error("Enter a description and an amount greater than zero.")
            return
        category = "Income" if kind == "Income" else categorise(desc) if cat == "Auto-detect" else cat
        row = dict(
            date=day.isoformat(),
            description=desc,
            kind=kind,
            category=category,
            amount_paise=paise(amount),
            mode=mode,
            import_key="manual-" + token,
        )
        db.add_transactions(ledger, [row])
        st.session_state[token_key] = uuid4().hex
        _saved(ledger, [row], f"Saved to {category} for {day:%d %b %Y}.")


def _statement(ledger):
    file = st.file_uploader(
        "Bank statement",
        type=["csv", "xlsx", "xls", "pdf"],
        key=f"file_{ledger}",
        help="Up to 12 MB. PDFs need selectable text or a transaction table.",
    )
    with st.expander("Supported columns and amount conventions"):
        st.write(
            "Include Date and Description, plus Debit/Credit columns or one Amount column. "
            "Optional columns include Type, Payment Mode and Category. Indian numeric dates use DD/MM/YYYY."
        )
        st.write(
            "Explicit Dr/Cr or Type determines direction. In Auto, unsigned amounts in a mixed signed column "
            "are income. In an all-positive list they are expenses. Check the preview before saving."
        )
    if not file:
        st.download_button(
            "Download sample CSV",
            (db.ROOT / "data/demo_statement.csv").read_bytes(),
            "demo_statement.csv",
            "text/csv",
            icon=":material/download:",
        )
        return
    choice = st.selectbox("Unsigned amounts without a type", ["Auto", "Expense", "Income"])
    data = file.getvalue()
    sig = hashlib.sha256(data).hexdigest() + file.name.lower().split(".")[-1] + choice
    state = f"preview_{ledger}"
    if st.session_state.get(state, (None,))[0] != sig:
        try:
            st.session_state[state] = (sig, read_statement(file.name, data, choice))
        except StatementError as exc:
            st.error(str(exc))
            st.info("Choose Manual entry above to record a payment.")
            return
    preview = st.session_state[state][1]
    st.subheader(f"Review {len(preview.rows)} transactions")
    st.caption(
        "Adjust suggested categories or untick rows to exclude them. Income keeps the Income category."
    )
    for note in preview.notes:
        st.caption(note)
    if preview.issues:
        with st.expander(f"Review import warnings ({len(preview.issues)})", expanded=True):
            for issue in preview.issues[:30]:
                st.text(issue)
            if len(preview.issues) > 30:
                st.caption("Download the full list to review the remaining warnings.")
            st.download_button(
                "Download warning list", "\n".join(preview.issues), "import_warnings.txt"
            )
    review = pd.DataFrame(preview.rows)[
        ["date", "description", "kind", "category", "mode", "amount_paise"]
    ].copy()
    review["amount_paise"] /= 100
    review.columns = ["Date", "Description", "Type", "Category", "Payment mode", "Amount"]
    review.insert(0, "Include", True)
    edited = st.data_editor(
        review,
        hide_index=True,
        width="stretch",
        key=f"preview_edit_{ledger}_{sig}",
        disabled=["Date", "Description", "Type", "Payment mode", "Amount"],
        column_config={
            "Category": st.column_config.SelectboxColumn(
                options=[*CATEGORIES, "Income"], required=True
            ),
            "Amount": st.column_config.NumberColumn(format="₹ %.2f"),
        },
    )
    if st.button("Import selected transactions", type="primary", disabled=not edited.Include.any()):
        selected = []
        for index, record in edited[edited.Include].iterrows():
            row = dict(preview.rows[index])
            if row["kind"] == "Expense" and record.Category not in CATEGORIES:
                st.error("Choose an expense category for each selected debit.")
                return
            row["category"] = "Income" if row["kind"] == "Income" else record.Category
            selected.append(row)
        count = db.add_transactions(ledger, selected)
        _saved(
            ledger,
            selected,
            f"Imported {count} transactions. Skipped {len(selected) - count} previously imported rows.",
        )


def show():
    ledger, _ = selection()
    header("Add transactions", "Import a statement or record a payment in your ledger.")
    entry_key = f"entry_{ledger}"
    if st.session_state.pop("_open_manual_entry", False):
        st.session_state[entry_key] = "Manual entry"
    elif entry_key not in st.session_state:
        st.session_state[entry_key] = "Bank statement"
    source = st.segmented_control(
        "Entry method",
        ["Bank statement", "Manual entry"],
        key=entry_key,
    )
    if months := st.session_state.pop(f"alert_months_{ledger}", None):
        frame = db.transactions(ledger)
        for label in months:
            month = pd.Period(label, freq="M")
            alerts(ledger, month, month_of(frame, month), show_month=True)
    with st.container(border=True, key="import-panel"):
        if source == "Manual entry":
            _manual(ledger)
        else:
            _statement(ledger)
