"""Read bank statements and produce reviewable, validated ledger rows."""

import csv
import hashlib
import io
import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path

import pandas as pd
import pdfplumber

from categorise import CATEGORIES, categorise, payment_mode

ALIASES = {
    "date": ("date", "txn date", "transaction date", "trans date", "posting date", "value date"),
    "description": (
        "description",
        "narration",
        "particulars",
        "merchant",
        "details",
        "transaction details",
        "remarks",
        "transaction description",
    ),
    "amount": ("amount", "transaction amount", "txn amount", "amount inr", "signed amount"),
    "debit": (
        "debit",
        "debits",
        "withdrawal",
        "withdrawals",
        "withdrawal amount",
        "debit amount",
        "withdrawal amt",
        "dr amount",
        "paid out",
    ),
    "credit": (
        "credit",
        "credits",
        "deposit",
        "deposits",
        "deposit amount",
        "credit amount",
        "deposit amt",
        "cr amount",
        "paid in",
    ),
    "kind": ("type", "kind", "direction", "transaction type", "dr cr", "debit credit", "cr dr"),
    "mode": ("mode", "payment mode", "payment method", "channel"),
    "category": ("category", "expense category"),
}
DATE_PATTERN = r"(?:\d{4}[-/]\d{1,2}[-/]\d{1,2}|\d{1,2}[-/. ](?:\d{1,2}|[A-Za-z]{3})[-/. ]\d{2,4})"
CREDIT = {"cr", "c", "credit", "income", "deposit", "received"}
DEBIT = {"dr", "d", "debit", "expense", "withdrawal", "paid"}
MAX_BYTES = 12 * 1024 * 1024


class StatementError(ValueError):
    pass


@dataclass
class Preview:
    rows: list = field(default_factory=list)
    issues: list = field(default_factory=list)
    notes: list = field(default_factory=list)


def _text(value):
    return "" if pd.isna(value) else str(value).strip()


def _header(value):
    text = re.sub(r"\((?:in\s+)?(?:rs\.?|inr|₹)\)", "", _text(value).lower())
    return re.sub(r"[^a-z0-9]+", " ", text).strip()


def _columns(row):
    names = [_header(v) for v in row]
    return {
        key: next(names.index(alias) for alias in group if alias in names)
        for key, group in ALIASES.items()
        if any(alias in names for alias in group)
    }


def _recognised(cols):
    return {"date", "description"} <= cols.keys() and bool({"amount", "debit", "credit"} & cols.keys())


def money(value):
    """Return unsigned paise and an optional explicit debit/credit marker."""
    raw = _text(value).replace("\u00a0", " ").strip()
    if raw in ("", "-", "—"):
        return 0, None
    raw = re.sub(r"(?i)(?:INR|Rs\.?|₹)", "", raw).strip()
    suffix = re.search(r"\s*\(?(dr|cr)\.?\)?\s*$", raw, re.I)
    marker = None
    if suffix:
        marker = "Expense" if suffix.group(1).lower() == "dr" else "Income"
        raw = raw[: suffix.start()].strip()
    negative = raw.startswith("-") or (raw.startswith("(") and raw.endswith(")"))
    if raw.startswith("(") and raw.endswith(")"):
        raw = raw[1:-1].strip()
    if not re.fullmatch(r"[+-]?(?:\d+|\d{1,3}(?:,\d{2})*,\d{3}|\d{1,3}(?:,\d{3})+)(?:\.\d{1,2})?", raw):
        raise ValueError("Invalid INR amount.")
    try:
        amount = int(abs(Decimal(raw.replace(",", ""))) * 100)
    except (InvalidOperation, OverflowError, ValueError) as exc:
        raise ValueError("Invalid INR amount.") from exc
    if amount > 10**14:
        raise ValueError("Amount exceeds the supported range.")
    return amount, marker or ("Expense" if negative else "Income" if raw.startswith("+") else None)


def parse_date(value):
    if isinstance(value, (date, datetime, pd.Timestamp)):
        return pd.Timestamp(value).date().isoformat()
    raw = _text(value)
    if not re.fullmatch(DATE_PATTERN, raw):
        raise ValueError("Invalid date. Use YYYY-MM-DD or DD/MM/YYYY.")
    try:
        return pd.to_datetime(raw, dayfirst=not bool(re.match(r"^\d{4}", raw))).date().isoformat()
    except (ValueError, OverflowError) as exc:
        raise ValueError("Invalid calendar date.") from exc


def _consume(table, preview, label, policy, inherited=None):
    header, cols = None, inherited
    for i, row in enumerate(table[:50]):
        candidate = _columns(row)
        if _recognised(candidate):
            header, cols = i, candidate
            break
    if not cols:
        return None
    start = header + 1 if header is not None else 0
    entries = table[start:]

    def cell(row, key):
        return row[cols[key]] if key in cols and cols[key] < len(row) else ""

    # A mixed signed column usually represents a cash-flow statement.
    mixed = "amount" in cols and any(
        re.search(r"^\s*(?:₹|INR|Rs\.?)?\s*[-(]", _text(cell(r, "amount"))) for r in entries
    )
    positive_kind = "Income" if policy == "Income" or (policy == "Auto" and mixed) else "Expense"
    if "amount" in cols and not {"debit", "credit"} & cols.keys():
        note = f"Unsigned amounts without a type are treated as {positive_kind.lower()}."
        if note not in preview.notes:
            preview.notes.append(note)
    for idx, row in enumerate(entries, start=start + 1):
        if not any(_text(x) for x in row) or _recognised(_columns(row)):
            continue
        try:
            day = parse_date(cell(row, "date"))
            desc = " ".join(_text(cell(row, "description")).split())
            if re.fullmatch(
                r"(?:opening|closing|brought forward|carried forward)\s+balance|balance\s+[bc]/f",
                desc,
                re.I,
            ):
                raise ValueError("Balance summary excluded.")
            if not desc or len(desc) > 1000:
                raise ValueError("Description must contain 1–1,000 characters.")
            if {"debit", "credit"} & cols.keys():
                debit, _ = money(cell(row, "debit"))
                credit, _ = money(cell(row, "credit"))
                if bool(debit) == bool(credit):
                    raise ValueError("Exactly one debit or credit must be non-zero.")
                amount, kind = (debit, "Expense") if debit else (credit, "Income")
            else:
                amount, marker = money(cell(row, "amount"))
                explicit = _text(cell(row, "kind")).lower().strip(".")
                if explicit and explicit not in CREDIT | DEBIT:
                    raise ValueError("Unknown transaction type.")
                kind = (
                    "Income"
                    if explicit in CREDIT
                    else "Expense"
                    if explicit in DEBIT
                    else marker or positive_kind
                )
                if amount <= 0:
                    raise ValueError("Amount must be greater than zero.")
            category = _text(cell(row, "category")).title()
            if category not in CATEGORIES:
                category = categorise(desc)
            preview.rows.append(
                dict(
                    date=day,
                    description=desc,
                    kind=kind,
                    amount_paise=amount,
                    category=category if kind == "Expense" else "Income",
                    mode=payment_mode(_text(cell(row, "mode")), desc),
                )
            )
        except (ValueError, OverflowError) as exc:
            preview.issues.append(f"{label}, row {idx}: {exc}")
    return cols


def _csv_table(data):
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            decoded = data.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    else:
        raise StatementError("Save the CSV as UTF-8 and try again.")
    sample = "\n".join(line for line in decoded.splitlines()[:50] if line.strip())
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
        sep = dialect.delimiter
    except csv.Error:
        # Preambles and footers can confuse the sniffer.
        sep = max(
            ",;\t|", key=lambda s: max((line.count(s) for line in sample.splitlines()), default=0)
        )
    return list(csv.reader(io.StringIO(decoded), delimiter=sep))


def _pdf(data, preview, policy):
    last_cols, last_width = None, None
    with pdfplumber.open(io.BytesIO(data)) as doc:
        for number, page in enumerate(doc.pages, 1):
            label = f"PDF page {number}"
            before = len(preview.rows)
            for table in page.extract_tables():
                if not table:
                    continue
                inherit = last_cols if len(table[0]) == last_width else None
                cols = _consume(table, preview, label, policy, inherit)
                if cols:
                    last_cols, last_width = cols, len(table[0])
            if len(preview.rows) > before:
                continue
            # Borderless statements can still have stable text columns.
            aligned = page.extract_tables(
                {"vertical_strategy": "text", "horizontal_strategy": "text", "min_words_vertical": 2}
            )
            for table in aligned:
                _consume(table, preview, label, policy)
            if len(preview.rows) > before:
                continue
            # Text fallback accepts one dated entry with an explicit amount direction.
            lines = (page.extract_text() or "").splitlines()
            rows = [["Date", "Description", "Amount"]]
            for line in lines:
                if not re.match(rf"^{DATE_PATTERN}\s", line):
                    continue
                match = re.fullmatch(
                    rf"({DATE_PATTERN})\s+(.+?)\s+((?:[+-]\s*[\d,]+(?:\.\d{{2}})?|[\d,]+(?:\.\d{{2}})?\s*(?:Dr|Cr)))",
                    line,
                    re.I,
                )
                if match and not re.search(
                    r"(?:\s[+-]?[\d,]+(?:\.\d{1,2})?|\b(?:Dr|Cr))\s*$", match[2], re.I
                ):
                    rows.append([match[1], match[2], match[3].replace(" ", "")])
                else:
                    preview.issues.append(f"{label}: unrecognised dated line. Review it manually.")
            if len(rows) > 1:
                _consume(rows, preview, label, policy)
            if len(preview.rows) == before:
                preview.issues.append(
                    f"{label}: no supported transactions found. Check this page manually."
                )


def read_statement(filename, data, positive_policy="Auto"):
    if not data or len(data) > MAX_BYTES:
        raise StatementError("Choose a non-empty file up to 12 MB.")
    if positive_policy not in ("Auto", "Expense", "Income"):
        raise StatementError("Unknown amount convention.")
    preview = Preview()
    ext = Path(filename).suffix.lower()
    try:
        if ext == ".csv":
            _consume(_csv_table(data), preview, "CSV", positive_policy)
        elif ext in (".xlsx", ".xls"):
            with pd.ExcelFile(
                io.BytesIO(data), engine="openpyxl" if ext == ".xlsx" else "xlrd"
            ) as book:
                for name in book.sheet_names:
                    frame = book.parse(name, header=None, dtype=object, keep_default_na=False)
                    if not _consume(frame.values.tolist(), preview, name, positive_policy):
                        preview.issues.append(f"Sheet {name}: no recognised header.")
        elif ext == ".pdf":
            _pdf(data, preview, positive_policy)
        else:
            raise StatementError("Choose CSV, XLSX, XLS or PDF, or use Manual entry.")
    except StatementError:
        raise
    except Exception as exc:
        raise StatementError(
            "Could not read this file. Try an unlocked statement, a CSV export or Manual entry."
        ) from exc
    if not preview.rows:
        detail = f" {preview.issues[0]}" if preview.issues else ""
        raise StatementError(
            "No importable transactions. Use Date, Description and Amount or Debit/Credit. "
            "Scanned PDFs need a CSV export or Manual entry." + detail
        )
    counts = Counter()
    for row in preview.rows:
        parts = [row["date"], row["description"].casefold(), row["kind"], str(row["amount_paise"])]
        base = "\x1f".join(parts)
        counts[base] += 1
        row["import_key"] = hashlib.sha256(f"{base}\x1f{counts[base]}".encode()).hexdigest()
    return preview


def paise(rupees):
    return int((Decimal(str(rupees)) * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def inr(value, decimals=False):
    value = int(round(value))
    whole, fraction = divmod(abs(value), 100)
    digits = str(whole)
    if len(digits) > 3:
        front, tail = digits[:-3], digits[-3:]
        groups = []
        while front:
            groups.insert(0, front[-2:])
            front = front[:-2]
        digits = ",".join([*groups, tail])
    return (
        ("−" if value < 0 else "") + "₹" + digits + (f".{fraction:02}" if decimals or fraction else "")
    )
