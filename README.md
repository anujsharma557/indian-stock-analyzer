# Indian Stock Analyzer

Fetches data for Indian stocks, scores them on simple fundamentals, and ranks a top 5.

## Project layout

```
analyzer/
  db.py                    database tables (SQLite now, PostgreSQL later)
  loaders.py               saves plug output into the database, safe to re-run
  scoring.py               the scoring rules (plain arithmetic, edit the weights here)
  scoring_runner.py        reads the database, runs the scoring, saves the results
  report.py                turns a ranking into readable text
  web.py                   the web app's server and JSON API
  static/                  the web page (index.html, style.css, app.js)
  cli.py                   command-line tool
  sources/
    base.py                contracts every data plug must follow
    nse_universe.py        plug: Nifty 100 company list from NSE
    yahoo_prices.py        plug: daily prices from Yahoo Finance (unofficial)
tests/                     offline tests, no internet needed
data/                      the SQLite file lives here (not committed)
```

## Setup

```bash
python3 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python -m analyzer.db            # creates data/analyzer.db with all tables
```

## Load data

```bash
# 1. Load the Nifty 100 company list
python -m analyzer.cli load-universe

#    If the download fails, get the CSV from NSE's website yourself and use:
python -m analyzer.cli load-universe --csv-file ~/Downloads/ind_nifty100list.csv

# 2. Try prices for 3 companies first
python -m analyzer.cli load-prices --days 365 --limit 3

# 3. Then all of them (takes a few minutes)
python -m analyzer.cli load-prices --days 365

# Or choose specific stocks
python -m analyzer.cli load-prices --symbols RELIANCE,TCS

# 4. Yearly financials (revenue, profit, debt, ROE, P/E). Try a few first
python -m analyzer.cli load-fundamentals --limit 3
python -m analyzer.cli load-fundamentals
```

Run the same commands again any time: prices are never duplicated, and financials
for a year are updated in place.

About the financials from Yahoo (`yahoo_fundamentals.py`):
- Revenue and net profit are in rupees crore. Debt-to-equity is a ratio (0.5 = half).
  ROE is a percent, worked out as net profit divided by year-end equity.
- Usually about 4 years of annual data per company. Some companies have gaps.
- P/E is saved on the most recent year only.
- Promoter holding is NOT provided by Yahoo, so that column stays empty for now.
  It needs its own plug later.
- It is an unofficial free source, so spot-check a few numbers against the
  company's own results.

## Web app

```bash
pip install -r requirements.txt          # adds fastapi and uvicorn (first time only)
python -m analyzer.cli serve             # then open http://127.0.0.1:8000
```

- One button per ranking style (Balanced, Growth, Value, Safe). Clicking one fetches
  that ranking from the server and re-ranks the table. The style is saved in the link
  (for example `http://127.0.0.1:8000/#growth`).
- "Show" picks the top 5, 10, 20 or all. "Top 5" always means the five best by overall
  rank within the current sector filter. A search shows every match, not just the top.
- Click a column heading to sort by that check. Click a company to open its scores, the
  numbers behind them, strengths and risks, yearly financials and a one-year price chart.
- On a phone the table becomes a list; the five check scores are in the detail panel.
- The page reads whatever is in `data/analyzer.db` each time, so after you run the load or
  `score` commands, just reload the page. Nothing is cached.
- `--host 127.0.0.1` (the default) means only your own computer can open it. Do not
  expose it to the internet as it stands: there is no login.

How it is built: `analyzer/web.py` is the server (a small JSON API at `/api/ranking`,
`/api/company/<symbol>`, `/api/profiles`), and `analyzer/static/` holds the page
(`index.html`, `style.css`, `app.js`). The page uses no outside libraries or websites.

## Score and rank

```bash
python -m analyzer.cli score                      # score everything, save to the scores table
python -m analyzer.cli top                        # show the top 5 with reasons
python -m analyzer.cli top --n 10 --profile safe  # profiles: balanced, growth, value, safe
```

Each company gets five scores from 0 to 100, using only the numbers in the database
(plain arithmetic, no AI). Every score is a straight line between a "worst" and a
"best" value, set by constants at the top of `analyzer/scoring.py`:

| Check | What it measures | 0 points | 100 points |
|---|---|---|---|
| Growth | Revenue and profit growth per year | 0% | 15% revenue, 20% profit |
| Health | Debt-to-equity, and share of years with a profit | debt 2.0 | debt 0.2 |
| Efficiency | Average ROE over up to 4 years | 5% | 20% |
| Ownership | Promoter holding (skipped until that data exists) | 25% | 50% |
| Valuation | P/E compared with the median of its sector, or of the market if the sector is small | 1.5x median | 0.7x median |

Rules worth knowing:
- If a score cannot be worked out (missing data), it is skipped and the other weights
  are scaled up. The report shows "data coverage" so you can see how complete it was.
  A company needs at least 3 scores to be ranked.
- Banks and finance companies are not judged on debt-to-equity, since borrowing is
  their business.
- A company with a loss in its latest year gets no credit for profit growth.
- Debt-to-equity of 1.5 or more is always listed under "Risks to know".
- Changing the weights or anchors changes the ranking. Open `scoring.py` and edit them.
- Scores are saved by date. Running `score` twice on one day replaces that day's rows;
  a new day adds new rows. The table does not record which profile was used, so use one
  profile per day when you save.

## Tests

```bash
pip install httpx                        # only needed for the web app's API tests
python -m unittest discover -s tests -t . -v
```

## Notes

- Raw data (prices, fundamentals) is kept separate from computed scores.
- Every raw row records its source and fetch time.
- Scores are never overwritten; each run adds rows with its own run date.
- Keep API keys in `.env`, never in code.
- Yahoo Finance is an unofficial source and can break; the plug design lets you swap it later.

## Daily market report

Seven sections: market direction, Nifty 50, Bank Nifty, technical indicators, FII/DII activity,
trading opportunity, risk assessment.

    python -m analyzer.cli market-report                      # prints it and saves to data/reports/
    python -m analyzer.cli market-report --fii-dii-file examples/fii_dii_template.csv
    python -m analyzer.cli serve                              # then open http://127.0.0.1:8000/market

- Index prices and India VIX come from Yahoo (^NSEI, ^NSEBANK, ^INDIAVIX).
- FII/DII comes from NSE's unofficial endpoint, which sometimes blocks scripts. If it does, the
  report still builds without that section. Fill in `examples/fii_dii_template.csv` and pass
  `--fii-dii-file`, or set the `FII_DII_FILE` environment variable (the web page uses that).
- The web page caches a report for 15 minutes; "Refresh data" fetches again.
- All rules are plain arithmetic with thresholds in `analyzer/market/analysis.py`. They are
  starting guesses, not tuned values.
- Trading setups are education only. Recommending specific trades to others may need SEBI
  registration; check before sharing this with anyone.
- Tested with synthetic data only; live NSE/Yahoo access has not been verified.
# indian-stock-analyzer
