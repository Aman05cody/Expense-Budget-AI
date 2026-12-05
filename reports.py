"""Generate a PDF or Excel workbook from the exact report selection."""

from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape

import matplotlib
import pandas as pd
from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    Image,
    LongTable,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    TableStyle,
)

from analytics import category_totals, totals
from charts import printable_chart
from data_utils import inr


def report_frames(frame, period, scope, extras=None):
    spend, income, net = totals(frame)
    tx = frame[["date", "description", "kind", "category", "mode", "amount_paise"]].copy()
    tx.columns = ["Date", "Description", "Type", "Category", "Payment mode", "Amount (INR)"]
    tx["Date"] = tx.Date.dt.strftime("%Y-%m-%d")
    tx["Amount (INR)"] = tx["Amount (INR)"] / 100
    categories = category_totals(frame)
    out = {
        "Summary": pd.DataFrame(
            {
                "Period": [period],
                "Selection": [scope],
                "Transactions": [len(frame)],
                "Income (INR)": [income / 100],
                "Spending (INR)": [spend / 100],
                "Net savings (INR)": [net / 100],
            }
        ),
        "Transactions": tx,
        "Categories": pd.DataFrame(
            {"Category": categories.index, "Spending (INR)": categories.values / 100}
        ),
    }
    for label, key in [
        ("Daily", frame.date.dt.strftime("%Y-%m-%d")),
        ("Monthly", frame.date.dt.strftime("%Y-%m")),
    ]:
        rows = []
        for day, group in frame.groupby(key):
            s, i, n = totals(group)
            rows.append([day, i / 100, s / 100, n / 100])
        out[label] = pd.DataFrame(
            rows, columns=["Period", "Income (INR)", "Spending (INR)", "Net savings (INR)"]
        )
    out.update(extras or {})
    return out


def excel_report(frame, period, scope, extras=None):
    output = BytesIO()
    options = {"strings_to_formulas": False, "strings_to_urls": False}
    with pd.ExcelWriter(output, engine="xlsxwriter", engine_kwargs={"options": options}) as writer:
        book = writer.book
        header = book.add_format(
            {"bold": True, "bg_color": "#165A4D", "font_color": "white", "valign": "vcenter"}
        )
        cash = book.add_format({"num_format": '"₹"#,##0.00;[Red]-"₹"#,##0.00'})
        wrap = book.add_format({"text_wrap": True, "valign": "top"})
        for name, data in report_frames(frame, period, scope, extras).items():
            data.to_excel(writer, sheet_name=name, index=False)
            sheet = writer.sheets[name]
            sheet.freeze_panes(1, 0)
            sheet.set_row(0, 26)
            for index, col in enumerate(data.columns):
                sheet.write(0, index, col, header)
                width = min(
                    72,
                    max(len(col) + 3, data[col].astype(str).str.len().max() + 2 if len(data) else 12),
                )
                cell_format = cash if "(INR)" in col else wrap if width >= 40 else None
                sheet.set_column(index, index, width, cell_format)
            if len(data):
                sheet.autofilter(0, 0, len(data), len(data.columns) - 1)
    return output.getvalue()


def pdf_report(frame, period, scope, extras=None):
    fonts = Path(matplotlib.get_data_path()) / "fonts" / "ttf"
    for name, file in [("BudgetSans", "DejaVuSans.ttf"), ("BudgetBold", "DejaVuSans-Bold.ttf")]:
        if name not in pdfmetrics.getRegisteredFontNames():
            pdfmetrics.registerFont(TTFont(name, str(fonts / file)))
    output = BytesIO()
    doc = SimpleDocTemplate(
        output,
        pagesize=A4,
        rightMargin=16 * mm,
        leftMargin=16 * mm,
        topMargin=17 * mm,
        bottomMargin=17 * mm,
        title="Expense Budget AI Advisor | Spending report",
    )

    def para(text, size=9, bold=False, align=0):
        style = ParagraphStyle(
            "body",
            fontName="BudgetBold" if bold else "BudgetSans",
            fontSize=size,
            leading=size * 1.42,
            textColor=colors.HexColor("#19392F"),
            alignment=align,
        )
        return Paragraph(escape(str(text)), style)

    def heading(title):
        return [Spacer(1, 12), para(title, 13, True), Spacer(1, 6)]

    def table(data, widths):
        tab = LongTable(data, colWidths=widths, repeatRows=1, hAlign="LEFT")
        tab.setStyle(
            TableStyle(
                [
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#DCEFE7")),
                    ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F4F8F6")]),
                    ("LEFTPADDING", (0, 0), (-1, -1), 5),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                    ("TOPPADDING", (0, 0), (-1, -1), 4),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ]
            )
        )
        return tab

    frames = report_frames(frame, period, scope, extras)
    spend, income, net = totals(frame)
    story = [
        para("Expense Budget AI Advisor", 10, True),
        Spacer(1, 8),
        para("Spending report", 24, True),
        para(period, 12),
        Spacer(1, 6),
        para(scope),
        para(f"{len(frame)} matching transactions"),
    ]
    story += heading("Cash flow")
    story.append(
        table(
            [
                [para(x, 9, True) for x in ["Income", "Spending", "Net savings"]],
                [para(inr(x, True), 13, True) for x in (income, spend, net)],
            ],
            [doc.width / 3] * 3,
        )
    )
    chart = printable_chart(category_totals(frame))
    if chart:
        story += heading("Spending by category")
        story.append(Image(chart, width=doc.width, height=doc.width * 2.55 / 7.3))

    def add_frame(name, data, fractions=None):
        widths = (
            [doc.width * v for v in fractions]
            if fractions
            else [doc.width / len(data.columns)] * len(data.columns)
        )
        rows = [[para(c, 8, True) for c in data.columns]]
        for row in data.itertuples(index=False, name=None):
            rows.append(
                [
                    para(
                        inr(round(v * 100), True)
                        if "(INR)" in c and isinstance(v, (int, float))
                        else v,
                        8,
                        align=TA_RIGHT if "(INR)" in c else 0,
                    )
                    for c, v in zip(data.columns, row)
                ]
            )
        story.extend(heading(name))
        story.append(table(rows, widths))

    add_frame("Monthly totals", frames["Monthly"])
    story.append(PageBreak())
    add_frame("Transactions", frames["Transactions"], [0.13, 0.30, 0.105, 0.15, 0.14, 0.175])
    add_frame("Daily totals", frames["Daily"])
    for name, data in (extras or {}).items():
        story.append(PageBreak())
        add_frame(name, data, [0.14, 0.18, 0.50, 0.18] if name == "Saving tips" else None)

    def footer(canvas, document):
        canvas.setFillColor(colors.HexColor("#567068"))
        canvas.setFont("BudgetSans", 8)
        canvas.drawString(16 * mm, 10 * mm, "Expense Budget AI Advisor")
        canvas.drawRightString(A4[0] - 16 * mm, 10 * mm, f"Page {document.page}")

    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return output.getvalue()
