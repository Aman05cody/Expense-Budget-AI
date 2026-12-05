"""Regression checks for statement handling, SQLite totals, forecasts and exports."""

import io
import json
import os
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

import openpyxl
import pandas as pd
import pdfplumber
from reportlab.pdfgen import canvas

import db
from advisor import get_tips
from analytics import budget_state, forecast, month_of, totals
from categorise import categorise
from data_utils import StatementError, inr, read_statement
from reports import excel_report, pdf_report


class LedgerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        env = patch.dict(
            os.environ,
            {
                "EXPENSE_DB_PATH": str(Path(self.temp.name) / "test.sqlite3"),
                "LLM_PROVIDER": "groq",
                "GROQ_API_KEY": "",
            },
        )
        env.start()
        self.addCleanup(env.stop)
        db.initialise()

    def sample(self):
        file = db.ROOT / "data/demo_statement.csv"
        rows = read_statement(file.name, file.read_bytes()).rows
        db.add_transactions("demo", rows)
        return db.transactions("demo")

    def test_sample_is_complete_and_isolated(self):
        frame = self.sample()
        self.assertEqual(len(frame), 150)
        self.assertEqual(frame.date.dt.to_period("M").nunique(), 3)
        self.assertEqual(len(set(frame[frame.kind == "Expense"].category)), 8)
        self.assertTrue(db.transactions("personal").empty)
        self.assertEqual(totals(month_of(frame, pd.Period("2026-11"))), (2637100, 5340000, 2702900))

    def test_merchants_modes_and_inr(self):
        self.assertEqual(
            [categorise(x) for x in ["UPI/SWIGGY/123", "Uber trip", "Amazon Pay", "XYZ 123"]],
            ["Food", "Travel", "Shopping", "Other"],
        )
        self.assertEqual(inr(-123456789), "−₹12,34,567.89")
        file = b"Date,Description,Amount,Mode\n03/04/2026,UPI/Swiggy,235.75,Card\n"
        row = read_statement("bank.csv", file).rows[0]
        self.assertEqual((row["date"], row["mode"], row["amount_paise"]), ("2026-04-03", "Card", 23575))

    def test_direction_and_rejected_rows(self):
        raw = (
            "Txn Date;Narration;Amount\n01/09/2026;Salary;20000\n02/09/2026;Metro;-40\n"
            "03/09/2026;Coffee;35 Dr\n04/09/2026;Refund;45Cr\nbad;Test;1\n05/09/2026;Empty;0"
        ).encode()
        preview = read_statement("bank.csv", raw)
        self.assertEqual([r["kind"] for r in preview.rows], ["Income", "Expense", "Expense", "Income"])
        self.assertEqual(len(preview.issues), 2)
        self.assertEqual(
            read_statement("a.csv", b"Date,Description,Amount\n2026-01-01,Salary,500", "Income").rows[
                0
            ]["kind"],
            "Income",
        )
        with self.assertRaises(StatementError):
            read_statement("bank.pdf", b"unreadable")

    def test_excel_preamble_and_split_columns(self):
        out = io.BytesIO()
        pd.DataFrame(
            [
                ["Bank statement", "", "", ""],
                ["Txn Date", "Narration", "Withdrawal Amt.", "Deposit Amt."],
                [date(2026, 9, 2), "Uber ride", "1,250.40", "-"],
                [date(2026, 9, 3), "Salary", "", 10000],
                [date(2026, 9, 4), "Ambiguous", 500, 300],
            ]
        ).to_excel(out, index=False, header=False)
        p = read_statement("bank.xlsx", out.getvalue())
        self.assertEqual(
            [(r["kind"], r["amount_paise"]) for r in p.rows], [("Expense", 125040), ("Income", 1000000)]
        )
        self.assertEqual(len(p.issues), 1)

    def test_pdf_text_and_unrecognised_page(self):
        out = io.BytesIO()
        pdf = canvas.Canvas(out)
        pdf.drawString(50, 730, "05/09/2026 Swiggy lunch 240.50 Dr")
        pdf.drawString(50, 710, "06/09/2026 Salary 50,000.00 Cr")
        pdf.showPage()
        pdf.drawString(50, 710, "Unsupported summary page")
        pdf.save()
        p = read_statement("bank.pdf", out.getvalue())
        self.assertEqual(
            [(r["kind"], r["amount_paise"]) for r in p.rows], [("Expense", 24050), ("Income", 5000000)]
        )
        self.assertTrue(any("page 2" in msg for msg in p.issues))

    def test_overlapping_import_and_correction(self):
        head = b"Date,Description,Debit,Credit\n"
        a = b"2026-09-01,Metro,40,\n"
        b = b"2026-09-02,Refund,,10\n"
        rows = read_statement("a.csv", head + a + a).rows
        self.assertEqual(db.add_transactions("personal", rows), 2)
        other = read_statement("b.csv", head + a + a + b).rows
        self.assertEqual(db.add_transactions("personal", other), 1)
        frame = db.transactions("personal")
        first = int(frame[frame.kind == "Expense"].id.iloc[0])
        db.update_categories("personal", [(first, "Other")])
        self.assertEqual(db.add_transactions("personal", rows), 0)
        self.assertEqual(db.transactions("personal").set_index("id").loc[first, "category"], "Other")
        self.assertEqual(totals(frame), (8000, 1000, -7000))
        with self.assertRaises(ValueError):
            db.add_transactions(
                "personal", [dict(rows[0], import_key=None), dict(rows[0], category="Wrong")]
            )
        self.assertEqual(len(db.transactions("personal")), 3)

    def test_budget_boundaries_and_scope(self):
        self.assertEqual(
            [budget_state(x, 10000) for x in [8999, 9000, 10000, 10001]],
            ["On track", "Near limit", "Limit reached", "Over budget"],
        )
        db.save_budgets("personal", "2026-10", {"Food": 10000, "Overall": 50000})
        self.assertEqual(db.get_budgets("personal", "2026-10")["Overall"], 50000)
        self.assertFalse(db.get_budgets("personal", "2026-11"))
        db.save_budgets("personal", "2026-10", {"Food": 0})
        self.assertNotIn("Food", db.get_budgets("personal", "2026-10"))

    def test_forecast_cutoffs_missing_month_and_year_rollover(self):
        frame = self.sample()
        nov = pd.Period("2026-11")
        f = forecast(frame, nov, today=date(2026, 12, 4))
        self.assertAlmostEqual(
            f["predicted"], frame[frame.kind == "Expense"].amount_paise.sum() / 3, delta=4
        )
        self.assertEqual(f["remaining"], 1)
        self.assertEqual(f["year_end"], totals(frame)[2] + f["income"] - f["predicted"])
        g = forecast(frame, nov + 1, "Linear regression", today=date(2026, 12, 4))
        self.assertEqual((g["target"], g["remaining"], g["actual_net"]), (pd.Period("2027-01"), 12, 0))
        self.assertGreaterEqual(g["table"]["Linear regression"].min(), 0)
        with self.assertRaisesRegex(ValueError, "2026-09"):
            forecast(frame[frame.date.dt.month != 9], nov, today=date(2026, 12, 4))

    def test_offline_online_and_unavailable_advisor(self):
        frame = self.sample()
        month = pd.Period("2026-11")
        tips, source = get_tips(frame, month)
        self.assertTrue(5 <= len(tips) <= 7)
        self.assertIn("Local", source)
        self.assertTrue(all(t["estimate"] == round(t["rate"] * t["baseline"]) for t in tips))
        payload = {
            "tips": [
                {"id": t["id"], "title": "Plan ahead", "action": "Review your regular payments."}
                for t in tips
            ]
        }
        reply = {"choices": [{"message": {"content": json.dumps(payload)}}]}
        with patch.dict(os.environ, {"GROQ_API_KEY": "test-only"}):
            with patch("advisor.urlopen", return_value=io.BytesIO(json.dumps(reply).encode())) as call:
                online, source = get_tips(frame, month)
                self.assertTrue(source.startswith("Groq"))
                self.assertNotIn(b"Salary credit", call.call_args.args[0].data)
                self.assertEqual([t["estimate"] for t in tips], [t["estimate"] for t in online])
            with patch("advisor.urlopen", side_effect=OSError):
                self.assertIn("unavailable", get_tips(frame, month)[1])

    def test_full_filtered_exports(self):
        frame = self.sample().iloc[:4].copy()
        frame.iloc[0, frame.columns.get_loc("description")] = "=TEST-FORMULA"
        xlsx = openpyxl.load_workbook(io.BytesIO(excel_report(frame, "Selected range", "Demo")))
        sheet = xlsx["Transactions"]
        self.assertEqual(sheet.max_row, 5)
        self.assertEqual(sheet["B2"].data_type, "s")
        self.assertEqual(sheet["F2"].value, frame.iloc[0].amount_paise / 100)
        with pdfplumber.open(io.BytesIO(pdf_report(frame, "Selected range", "Demo"))) as pdf:
            text = "\n".join(p.extract_text() for p in pdf.pages)
        self.assertIn("4 matching transactions", text)
        self.assertIn("=TEST-FORMULA", text)
        self.assertIn("₹", text)


if __name__ == "__main__":
    unittest.main()
