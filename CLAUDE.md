# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Maintaining This File

This CLAUDE.md must be kept current and professional at all times. After every change to the codebase — new files, renamed scripts, altered architecture, changed commands — update the relevant sections of this file to reflect the new state. Do this automatically as part of the change, without being asked. This is mandatory, not optional.

## Git

Commit automatically, without asking, after every finished step - never leave work lying
unversioned (Lobot, 26.11.2026). This includes spike/helper scripts that could not be run yet
(e.g. waiting for credentials): commit them and say "not run yet" in the message. Pushing is
at my own discretion too - push finished work to `origin` (github.com/Lobot334/Centaro,
**public**) without asking. Never push personal data (names, IBANs, account data).

## Privacy - the repo is public

No personal data in tracked files, ever: no real names (own, family, contacts), addresses,
IBANs, account numbers, local shops/clubs, employers or amounts that identify the owner.
Personal categorization rules and settings are created in the UI and live only in
`data/finance.db`. Bank connection details (BLZ, FinTS server, product ID) live in
`data/fints_config.json`. `data/` is gitignored. Code seeds contain generic rules only.
Before every push: `git grep -i` for the owner's names and town.

## Running the App

```powershell
# Windows — sets up venv if missing, installs deps, starts Streamlit
.\start.bat

# Or manually after activating the venv:
streamlit run src/app.py
```

App runs at http://localhost:8501. There are no tests, no linter config, and no CI.
Smoke-testing is done via `streamlit.testing.v1.AppTest` against wrapper scripts that
call each view's `render()` (see git history), and visually via Playwright screenshots
(`playwright` is installed in the venv as a dev tool only — not in requirements.txt).

## Architecture

```
PDF (Sparkasse statement) → parser.py → db.py → analysis.py → views/*.py (Streamlit)
```

- **`src/parser.py`** — Extracts transactions from PDFs using `pypdfium2`. Anchor regex
  `DD.MM.YYYY DD.MM.YYYY ±N,NN EUR`, recipient/purpose split via `VERW_INDICATORS`
  heuristics. Dedup via SHA256 hash → `tx_id`.
- **`src/db.py`** — All SQLite access (raw `sqlite3`, no ORM). Seeds ~24 categories and
  ~30 **generic** regex rules (chains, public bodies only - see Privacy); `init_db()` also runs **idempotent migrations** (new categories/rules,
  color re-theme via `farben_v2` settings flag, Sparplan→Sparen group, lookahead-regex fix,
  BAföG rule narrowed to the `511-` file number). New rules are picked up automatically via
  `rule_name`; **changing an existing rule needs its own `UPDATE` migration**, and renaming
  one creates a duplicate instead of renaming it.
  Categorization order: `manual_overrides` → **system rule BAföG-Rücklage**
  (`is_ruecklage_transfer`: transfer to own account over a multiple of `bafoeg_rate`)
  → regex rules by `prioritaet DESC` → `"Sonstiges"`.
- **`src/analysis.py`** — Pure pandas computations, no Streamlit/SQL. Month completeness,
  monthly aggregates by group, BAföG stats & projection (`BAFOEG_DECKEL` = 10.010 € legal
  repayment cap), budget check vs. free budget (grant half + Kindergeld + variable income),
  month-vs-baseline comparison (baseline = all *complete* months except the target),
  **smoothed BAföG** (`bafoeg_verteilt`) and the income-vs-expense series
  (`einnahmen_ausgaben_verlauf` — income positive, expenses negative,
  `saldo = einnahmen + ausgaben`; `VERLAUF_EXTRAS` maps the UI labels for the optionally
  included groups Sparen/Einmalig/Transfers).
- **`src/theme.py`** — Cyberpunk theme: color tokens, CSS injection, Plotly template
  ("cyberpunk", registered as default), German EUR formatting (`eur`, `eur0`, `signed_eur`),
  HTML components `hero()` and `neon_bar()`. The 8 `SERIES` colors are CVD-validated
  against the dark panel surface — don't swap them casually. Neon glow colors are
  UI chrome only, never data marks. The global font CSS must not override
  `Material Symbols Rounded` (icons render as text otherwise — there's an explicit reset).
- **`src/app.py`** — Entry point: `st.set_page_config`, `st.navigation` over five views,
  global sidebar PDF upload.
- **`src/views/`** — One module per page, each exposing `render()`:
  `uebersicht` (cockpit: hero budget bar, KPIs, monthly trend, income-vs-expense-vs-saldo
  lines with a group toggle),
  `bafoeg` (Rücklage tracker,
  projection, budget check), `monatsvergleich` (month vs. baseline, per category, stacked),
  `transaktionen` (search/filter, inline re-categorization via `st.data_editor`),
  `verwaltung` (import, rules editor, categories editor, settings).
  `views/common.py` holds the cached `get_df()` (ttl=5), `refresh()`, month naming and the
  stable top-N category color map.

## Database (`data/finance.db`)

SQLite, created/migrated automatically. Key tables:

| Table | Purpose |
|---|---|
| `transactions` | Bank entries; PK is `tx_id` (SHA256 hash) |
| `categories` | Name, group (`gruppe`), color (`farbe`), sort order |
| `rules` | Regex rules: `empf_pattern` + `verw_pattern` + optional amount range + `prioritaet` |
| `manual_overrides` | Per-transaction category overrides; queried before rules |
| `settings` | Key-value store — see below |

Category **groups drive analytics**: `Einnahmen fix/variabel`, `Ausgaben fix/variabel`
(= "Konsum"), `Sparen` (ETF, leaves account but isn't consumption), `Einmalig` (excluded
from monthly stats), `Transfers` (incl. `BAföG-Rücklage`).

Settings keys: `studienstart` (DD.MM.YYYY), `semester_anzahl`, `bafoeg_monat`,
`bafoeg_rate`, `kindergeld_monat` (virtual income on the second account),
`eigenkonto_pattern` (regex for own-account transfers), `grossausgabe_schwelle`,
`farben_v2` (migration flag).

Dates are stored and displayed in German format `DD.MM.YYYY` throughout — not ISO 8601.

## Domain Logic (BAföG)

- A student receives `bafoeg_monat` per month (sometimes multi-month back payments -
  multiples of it), plus optional Kindergeld on a second account (not in the Giro data -
  added virtually via `kindergeld_monat`).
- Half of all BAföG is an interest-free loan. Transfers to the own savings account
  (`eigenkonto_pattern`, empty = system rule off) over multiples of `bafoeg_rate` are the
  repayment reserve ("Rücklage") - detected by the system rule.
- Projection assumes `semester_anzahl` × 6 funding months from `studienstart`; repayment
  is legally capped at 10.010 € (§ 18 BAföG) — the app surfaces this cap.
- The BAföG rule matches recipient `LANDESOBERKASSE\s+BADEN` **plus** the file number
  `511-` in the purpose. Card payments to the same cashier's office use a different format
  (`8881…x… DATUM …, … UHR`) and are not BAföG — without the second condition they used to
  land in the stats as negative BAföG.
- Back payments carry their target period in the Verwendungszweck
  (`511-…-2026/02/…` = February 2026 is the **last** month covered). `bafoeg_verteilt`
  spreads a payment over n = amount / `bafoeg_monat` months backwards from there, so the
  income line shows a flat monthly amount instead of 5k spikes. No marker → booking month + 1;
  negative amounts (reclaims) stay in their booking month.
- "Current month" is always the latest month in the data, and a month only counts as
  complete (and thus baseline-eligible) if data reaches past its last day.

## Key Design Decisions

- **pypdfium2** for PDF parsing (bundled PDFium, no external binaries).
- `tx_id` SHA256 hash = dedup mechanism — re-importing the same PDF is safe.
- All configuration lives in SQLite, editable in the UI (Verwaltung). No config files
  except `.streamlit/config.toml` (theme base colors).
- Filters/exclusions are applied in-memory on DataFrames in `analysis.py`, not as SQL.
- When testing against the running server: make sure **only one** Streamlit process
  listens on 8501 — a stale server keeps old modules in memory and serves mixed state.
