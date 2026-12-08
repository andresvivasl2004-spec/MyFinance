# MyFinance

A personal finance dashboard that turns raw bank exports into categorised
transactions, spending analytics, and anomaly detection — no manual
spreadsheet wrangling required.

Upload a bank statement (any format — the columns are auto-detected), the
app learns how to categorise your merchants over time, and you get a
dashboard with monthly spending breakdowns, investment allocation, and
outlier-month detection.

## Features

- **Auto-detection of any bank export** (`.xlsx`, `.xls`, `.csv`) — no need
  to tell it which bank the file came from; column roles (date, amount,
  description) are scored and picked automatically.
- **Learning categoriser** — known merchants are categorised instantly;
  unknown ones are asked about once and remembered from then on.
- **Self-transfer handling** — transfers between your own accounts are
  recognised by pairing their two halves, shown for review, and kept out of spending and income entirely. They are also
  excluded from the day-by-day calendar, because the two legs of one transfer
  often settle on different days and would otherwise look like a large
  unexplained outflow followed by an inflow.
- **Monthly analytics** — totals, per-category averages, standard deviation,
  and 95% confidence intervals, plus investment allocation by fund and
  account.
- **Anomaly detection** — flags unusually high/low spending months using the
  IQR (box-plot) method, and shows what your average looks like with those
  months excluded or redistributed.
- **Net worth over time** — cash and invested tracked month by month across
  every account, so you can see the split and how it got there.
- **Investment breakdown** — allocation by fund, by account and by asset
  class, plus how that mix has drifted over time. Asset classes are
  auto-detected and can be overridden per fund from the UI.
- **Interactive charts** — the time-series and spending charts are Vega-Lite,
  drawn in your browser: hover any month for exact figures, click a legend
  entry to isolate a series, drag to zoom.
- **Spending calendar** — a month grid showing the net movement of every day,
  with a click-through to that day's transactions.
- **Bank balance check** — type your real balances and the app says whether it
  agrees, when a difference appeared, and which transactions would explain it.
- **Cash forecast** — how long the cash on hand lasts at your current rate of
  spending, with an uncertainty band and no invented income.
- **Portfolio value and returns** — record what each fund is worth and see the
  gain and money-weighted return (XIRR) against what you paid in.
- **Recurring charges** — finds subscriptions and shows when a price went up.
- **What changed** — compares spending per month between two stretches of time.
- **Safe saves** — every save is backed up, verified and swapped in atomically.
- **Bank sync (optional)** — pulls transactions through GoCardless Bank Account
  Data if you have API keys; they go through the same review as an upload.
- **Duplicate detection** — flags transactions that look like the same entry
  imported twice, and remembers the ones you dismiss.
- **Editable category list** — add, remove, or reset spending categories
  from the UI.

## Project structure

```
.
├── app.py                   # Page, sidebar and tabs (entry point)
├── demo.py                  # The same app with made-up data
├── analysis.ipynb           # Notebook workflow (categorise → review → analyse)
├── tabs/                    # One file per tab, each with a render(ctx)
│   ├── common.py            # Loading, caching and the context every tab gets
│   ├── home.py              # Where you stand and what is worth a look
│   └── add_month.py, analysis.py, investments.py, net_worth.py,
│       calendar.py, anomalies.py, fix_categories.py, categories.py, theme.py
├── finance/                 # Core library, no screens
│   ├── paths.py, config.py  # Where data lives; the editable files
│   ├── auto_parser.py       # Detects file structure of any bank export
│   ├── categorizer.py       # Interactive/auto transaction categoriser
│   ├── self_transfer.py     # Pairs the two halves of a transfer
│   ├── storage.py           # Global Excel file: append, dedupe, load, backups
│   ├── processor.py         # Aggregates transactions into monthly stats
│   ├── overview.py          # What the home screen says
│   ├── reconcile.py         # Compares the app's cash with your real balances
│   ├── forecast.py, subscriptions.py, compare.py, exclusions.py, anomaly.py
│   ├── valuation.py, investments.py   # Fund values, returns and classes
│   ├── demo.py              # The made-up household
│   └── charts.py, interactive.py, style.py
├── scripts/import_excel.py  # CLI: import an already-categorised file
├── tests/                   # python -m unittest
└── data/
    ├── merchants.json                # Edit me: which shop is which category
    ├── bank_formats.json             # Edit me: how bank files look
    ├── categories.json               # Editable category list
    └── *.example.json                # Templates for your private files
```

### Your data stays yours

Your transactions live in `gastos_global.xlsx` at the project root, created
the first time you save a categorised import. That file — along with every
spreadsheet, CSV and PDF, your learned merchant map, your dismissed-duplicate
list and your fund classifications — is excluded by `.gitignore`. Nothing in
this repository contains real transactions, balances or holdings.

The funds you hold and the places you shop go in `data/private_data.json`,
which is ignored too. Copy `data/private_data.example.json` to that name and
fill in your own; the app also runs without it. Funds can also be added and
edited from the Investments tab ("Investments not matched to a fund" and "Your
funds"): each save is checked first, and the previous file is copied to
`data/backups/`.

## Try it first

```bash
pip install -r requirements.txt
streamlit run demo.py
```

Opens the whole app with a made-up household. It runs in a temporary folder
that is deleted when you stop it, so click anything. The sidebar has a sample
bank file to try the import with.

## Setup

```bash
pip install -r requirements.txt
streamlit run app.py
```

Then, in the app:
1. **Home** — where you stand, how the month compares with usual, and what is
   worth a look.
2. **Add New Month** — upload a bank export; confirm the auto-detected
   columns; categorise any unrecognised transactions; save.
3. **Expense Analysis** — monthly totals, category breakdowns and six
   interactive charts for any date range.
4. **Investments** — allocation by fund, account and asset class, and how the
   mix has changed over time.
5. **Net Worth** — cash vs invested, month by month, across your whole history.
6. **Calendar** — a month grid of daily net movement, click any day for detail.
7. **Anomalies** — which months were unusually high or low, what your average
   looks like once they're excluded, and possible duplicate transactions.
8. **Fix Categories** — correct the category of saved transactions.
9. **Categories** — add, remove, or reset the category list, and restore backups.

## Notebook workflow (alternative to the app)

`analysis.ipynb` walks through the same pipeline from a notebook:
categorise a raw file → review the table → append to the global Excel →
run the full statistical/chart analysis, including the anomaly detector.

## Supported banks

Built-in parsers exist for:
- **BBVA** — Excel export (Spanish column headers)
- **MyInvestor** — CSV export (Spanish column headers, tab-separated)

Both are Spanish banks, so their raw export files use Spanish column names
and merchant text — that's the banks' data format, not the app's language,
so those specific strings are intentionally left as-is in `categorizer.py`.

Any other bank's export can still be used via the Streamlit app's **Add New
Month** tab, which detects column roles rather than requiring configuration.

## Make it yours

Two files in `data/` hold everything specific to a country or a bank. Edit them
in any text editor and restart the app; a mistake is reported with its line.

- **`merchants.json`** — keywords under the category they belong to. Keywords
  match whole words; one written with spaces around it, like `" dia "`, matches
  exactly as written. `grocery_shops` names the shops in the grocery chart.
- **`bank_formats.json`** — `banks` are the formats for the command-line
  importer, `detection` the date formats and column words the app recognises,
  and `pdf` the layout of PDF statements. To support another language, add its
  words to `detection`.

Places that say something about you go in `data/private_data.json` instead.

## CLI tools

```bash
# Categorise a raw bank file interactively from the terminal
python -m finance.categorizer may.xlsx --bank bbva

# Import an already-categorised Excel file into the global file
python scripts/import_excel.py my_file.xlsx --source "MyInvestor"
```
