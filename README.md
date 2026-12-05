# Expense Budget AI Advisor — Smart Spending Tracker

A local Streamlit app for tracking income and expenses in Indian rupees. Import a bank statement, review its suggested categories, compare spending with your budget and explore next month's forecast.

## Live demo

Try the app online: [Expense Budget AI Advisor](https://expense-budget-ai.streamlit.app/).

## Quick start on Windows

Install Python 3.10 or later. Python 3.11 or 3.12 is a convenient choice. Extract the project ZIP, open PowerShell in the directory containing `Expense-Budget-AI`, and run:

```powershell
cd Expense-Budget-AI
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m streamlit run app.py
```

Use `py -3.12` if you have Python 3.12. These commands work without activating the environment. Open **http://localhost:8501**. Stop the app with Ctrl+C.

### macOS or Linux

```bash
cd Expense-Budget-AI
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m streamlit run app.py
```

## Try it in two minutes

1. Start on **Dashboard** in the **Demo ledger**. The bundled statement has **150 transactions**, including 144 expenses and six income entries. The app shifts the three sample months into the three most recently completed months on first launch.
2. Open **Budget** to see which categories crossed 90%. Expand **Edit monthly and category limits**, change a limit and save it. The dashboard reflects the change.
3. In **AI Advisor**, click **Get Saving Tips**. The demo works without a key. In **Prediction**, switch between the average and linear regression to compare estimates.
4. Open **Reports**, choose a range, search a merchant and click **Prepare downloads**. Download the filtered PDF or Excel workbook. The optional monthly sections add budget status, saving tips and forecasts.
5. Switch the sidebar workspace to **My ledger** for your own data. It starts empty. Importing and editing demo transactions affect only the demo ledger.

Use the sidebar reporting month to review historical data. Open Streamlit's **Settings → Theme** to choose Light or Dark. On a narrow screen, use the sidebar toggle to navigate.

## Optional LLM API setup

Copy the example file into the project root:

```powershell
# Windows PowerShell
Copy-Item .env.example .env
```

```bash
# macOS / Linux
cp .env.example .env
```

Example `.env` for Groq:

```dotenv
LLM_PROVIDER=groq
GROQ_API_KEY=your_key_here
GROQ_MODEL=llama-3.3-70b-versatile
```

For OpenAI, use:

```dotenv
LLM_PROVIDER=openai
OPENAI_API_KEY=your_key_here
OPENAI_MODEL=gpt-4o-mini
```

Use a model available in your provider account that supports Chat Completions and JSON object output. Restart Streamlit after changing `.env`. You can obtain credentials from the [Groq console](https://console.groq.com/keys) or the [OpenAI dashboard](https://platform.openai.com/api-keys).

**What leaves the computer?** Clicking **Get Saving Tips** with a configured key sends monthly category totals and proposed saving scenarios to the selected provider. Transaction descriptions, individual statement rows and PDFs stay local. The app calculates the rupee estimates before the model writes the wording. If the service is unavailable, the page displays locally generated tips and labels their source. Provider usage may incur charges.

## Features

| Page | What you can do |
| --- | --- |
| Upload | Preview CSV, Excel or text-based PDF statements. Correct suggested categories, exclude individual rows, review parsing warnings or add a manual expense/income entry. |
| Dashboard | See spending, income, net savings, top three categories, spending mix, daily bars and a six-month income/spending comparison. |
| Budget | Set an overall monthly limit and individual category limits. See spending, remaining balance and red warnings at 90%, at the limit and over budget. Zero removes a limit for that month. |
| AI Advisor | Get five or six actionable ideas when spending data is available. See the baseline, proposed reduction and potential rupee saving for each. |
| Prediction | Compare the three-month average with a scikit-learn linear regression for each category. See next month's estimated spending and year-end net savings. |
| Reports | Search descriptions and filter by dates, type, mode and category. Correct saved categories and export all matching rows to PDF or Excel. |

Expense categories are **Food, Travel, Shopping, Bills, Entertainment, Education, Health and Other**. Merchant phrases and local scikit-learn TF-IDF similarity provide the initial categories. For example, Swiggy maps to Food, Uber to Travel and Amazon to Shopping. Unrecognised descriptions go to Other. You can override a suggestion at import, on the manual form or later in Reports.

## Statement formats

Use the included `data/demo_statement.csv` as a template. Its original dates are September–November 2026. Importing that file yourself preserves the original dates. Only the automatic demo seed shifts dates.

```csv
Date,Description,Debit,Credit,Payment Mode
2026-11-01,Salary credit,,48000,Bank transfer
2026-11-02,Swiggy dinner,349.50,,UPI
2026-11-03,Uber ride,185,,Card
```

An alternative format uses one amount column:

```csv
Date,Description,Amount,Type,Payment Mode
03/11/2026,Metro recharge,300,Expense,UPI
04/11/2026,Freelance payment,4500,Income,Bank transfer
```

- **CSV** supports UTF-8, common Windows text encoding, comma, tab, pipe or semicolon delimiters. Quote amounts containing the delimiter, such as `"1,25,000.50"`.
- **Excel** supports `.xlsx` and `.xls`. Each worksheet is checked for a transaction header within its first 50 rows. A header can follow bank details.
- **Columns** can include `Txn Date`, `Value Date`, `Narration`, `Particulars`, `Withdrawal Amt.`, `Deposit Amt.`, `Debit` or `Credit`. Provide a transaction date and description. Use either separate debit/credit columns or a single amount. Supported optional type values include Expense, Income, Debit, Credit, Dr and Cr.
- **Dates** accept ISO dates, day-first bank dates and native Excel date cells. A numeric date such as `03/04/2026` means 3 April.
- **Direction** uses separate debit/credit columns first. For a single amount, an explicit Type takes precedence, followed by Dr/Cr or a sign. In Auto mode, unsigned amounts in a sheet containing negative amounts are income. In an all-positive list they are expenses. Use the import dropdown to change this assumption and check the preview.
- **PDF** supports selectable-text transaction tables with recognised headers and common aligned columns. The text fallback accepts entries such as `05/09/2026 Swiggy lunch 240.50 Dr`. Scans, locked PDFs and some bank layouts need the bank's CSV export or manual entry. Review unrecognised rows and pages before importing.
- **Payment mode** supports UPI, Cash, Card, Bank transfer and Other. When it is missing, the app looks for a mode in the description.
- **Duplicate imports** use the date, normalised description, direction, exact amount and occurrence number within the statement. Reimporting the same rows keeps previous category corrections. Identical same-day payments retain their multiplicity within a single file. Two indistinguishable payments split across different files may need manual entry for the second payment. Manual entries are independent of file imports.
- The upload size limit is **12 MB**. Amounts are stored as integer paise. Uncheck transfers between your own accounts or other entries you wish to exclude. Credits included in the ledger count as income, including refunds.

## How the numbers work

**Dashboard.** Spending sums expense entries. Net savings equals recorded income minus spending and may be negative. Category share uses monthly spending as its denominator. Month-over-month change compares the selected month's recorded spending with the previous month's recorded spending, including month-to-date values for an in-progress month. Missing months appear as gaps in the line chart.

**Advisor.** The selected calendar month and preceding two months form the review window. Each tip uses the category's average across months with records, including zero category spending in those months. A ₹4,000 average food bill and a 12% reduction give a possible ₹480/month. The amounts are scenarios, not guaranteed returns. A partial month can lower the average. With sparse data, several tactics can target the same category and their estimates can overlap.

**Prediction.** Forecasts require entries in each of three consecutive, completed calendar months. For a historical reporting month, the window ends in that month. If the reporting month is still in progress, training ends in the previous month. The target is always the month after the selected reporting month. Import complete statements for each training month. The app cannot infer whether an imported statement omits some transactions.

- Average method: average the category's three monthly expense totals.
- Regression method: fit a straight line to the three totals using month index as the feature, predict at the target month and floor negative category results at zero.
- Year-end net savings: add the target year's recorded net savings through the training cutoff to the projected number of remaining months × (average monthly income − chosen monthly spending estimate). If the current month is open, its partial records are replaced by a full projected month in this calculation. For a January target, the projection covers that new calendar year. Missing earlier records contribute no historical balance. No opening bank balance is assumed. The projection is withheld when training has no recorded income.

**Reports.** The date range and all filters apply to summary totals, every transaction, categories and daily/monthly breakdowns. The PDF includes a Matplotlib chart and a paginated table. Excel has separate worksheets with numeric currency cells. The optional monthly sections use the full reporting month's ledger and history independently of the transaction filters. The forecast annex includes both methods and uses the average method for its year-end estimate.

## Project structure

```text
Expense-Budget-AI/
├── app.py                   # Entry point, navigation and workspace
├── data_utils.py            # CSV, Excel and PDF normalisation
├── categorise.py            # Merchant matching and local classifier
├── db.py                    # SQLite transactions and budgets
├── analytics.py             # Monthly totals and forecasting
├── advisor.py               # Local estimates and LLM integration
├── charts.py                # Plotly and Matplotlib charts
├── reports.py               # PDF and Excel writers
├── demo.py                  # First-run, date-adjusted demo
├── ui.py                    # Shared layout and currency displays
├── views/                   # Six Streamlit pages
├── data/demo_statement.csv   # 150 sample transactions
├── tests/test_app.py         # Import, storage and analysis checks
├── .streamlit/config.toml
├── .env.example
├── .gitignore
├── requirements.txt
└── README.md
```

## Storage and verification

The default database is `data/expenses.sqlite3`, created on first run. Budgets and category edits survive restarts. To choose another location, set `EXPENSE_DB_PATH` in `.env` to an absolute writable path. Back up the file with the app stopped. The local app binds to the loopback address and uses one personal ledger; run it as a single-user app.

Run the automated tests from the project folder:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

On macOS/Linux, use `.venv/bin/python -m unittest discover -s tests -v`. Tests use temporary SQLite databases and a mocked online advisor response.

