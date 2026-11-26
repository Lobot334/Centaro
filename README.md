# Centaro

A self-hosted personal finance app: it collects your bank transactions, categorizes them
automatically and shows where your money goes, month by month. Your data stays on your own
machine. No cloud service and no third-party aggregator sees it.

> **Status:** the app is being rebuilt from a Streamlit prototype into a
> FastAPI backend with a responsive web UI, with automatic bank sync via FinTS.
> The sections below mark what exists today and what is planned.

## Features

### Today
- **Import** of German savings-bank account statements (PDF). Re-importing is safe because
  every transaction is deduplicated by a content hash.
- **Automatic categorization** through editable regex rules (recipient, purpose, amount
  range, priority). A manual override always beats a rule.
- **Overview:** income, expenses and balance of the current month, monthly trend,
  income vs. expenses vs. net savings, top categories and latest bookings.
- **Month comparison:** any month against the average of all other complete months, against
  the previous month, and per category with drill-down.
- **Transactions:** search, filter and recategorize inline.
- **Management:** rules, categories (grouped into fixed/variable income and expenses,
  savings, one-off items and transfers) and settings, all editable in the UI.

### Add-on: student insights
An optional module for students with German federal student aid (BAföG): it tracks how much
of the loan share is set aside, projects the repayment amount up to the legal cap and checks
whether you live within the non-repayable part. It stays out of the way for everyone else.

### Planned
- **Automatic bank sync via FinTS 3.0**: all accounts of a German bank, fetched directly
  from the bank. Approval runs through the bank's push-TAN app (decoupled TAN).
- **PayPal integration** (API or CSV export): PayPal debits on the checking account are
  resolved to the actual merchant instead of showing up as "PayPal".
- **Responsive web UI** that works on desktop and mobile and can be installed as a PWA.
- Optional hosting on an always-on device (e.g. a Raspberry Pi) for access from your phone.

## Getting started (Windows)

Requires **Python 3.10+**.

```powershell
.\start.bat
```

The first run creates a virtual environment and installs the dependencies (about two
minutes). The app then runs at http://localhost:8501.

Manual start:

```powershell
& .venv\Scripts\Activate.ps1
streamlit run src/app.py
```

## Architecture (current prototype)

```
PDF statement → parser → SQLite → analysis (pandas) → views (Streamlit)
```

```
src/
├── parser.py     # PDF → transactions (pypdfium2)
├── db.py         # SQLite access, categorization, idempotent migrations
├── analysis.py   # pure pandas computations, no UI code
├── theme.py      # dark theme, chart template, currency formatting
├── app.py        # entry point, navigation
└── views/        # one module per page
data/finance.db   # created and migrated on first run (not in git)
```

All configuration lives in the database and is editable in the UI. There are no config
files to maintain.

## Privacy

- Everything runs locally; `data/` is excluded from git.
- Bank credentials (planned FinTS sync) are stored in the operating system's credential
  store, never in the database or in the repository.

## Resetting the data

```powershell
Remove-Item data\finance.db
.\start.bat
```
