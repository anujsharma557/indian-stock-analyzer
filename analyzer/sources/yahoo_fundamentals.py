"""Fundamentals plug: yearly company financials from Yahoo Finance via yfinance.

What you get, per financial year:
  revenue, net_profit   in rupees crore (1 crore = 10 million)
  debt_to_equity        total debt divided by shareholders' equity (e.g. 0.5)
  roe                   net profit divided by year-end equity, in percent
  pe_ratio              the current P/E, saved on the most recent year only

What you do NOT get here:
  promoter_holding_pct  Yahoo does not provide it reliably. It stays empty until
                        we add another plug (for example NSE shareholding filings).

Heads up: this is an unofficial free source. Yahoo usually has about 4 years of
annual data, and numbers for Indian companies can be incomplete or occasionally
wrong. Treat it as a starting point, and swap in a better plug later if needed.
"""

import math

from .base import FundamentalsSource

CRORE = 1e7

# Row labels differ a little between companies, so we try several, ignoring
# spaces and capital letters.
REVENUE_LABELS = ["totalrevenue", "operatingrevenue"]
PROFIT_LABELS = ["netincome", "netincomecommonstockholders"]
DEBT_LABELS = ["totaldebt"]
EQUITY_LABELS = ["stockholdersequity", "commonstockequity"]


def _number(value):
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(number) else number


def _crore(value):
    return None if value is None else value / CRORE


def _normalise(label):
    return "".join(str(label).split()).lower()


def _find_row(frame, candidates):
    if frame is None or len(frame) == 0:
        return None
    by_label = {_normalise(label): label for label in frame.index}
    for candidate in candidates:
        if candidate in by_label:
            return frame.loc[by_label[candidate]]
    return None


def _value(row, column):
    if row is None:
        return None
    try:
        return _number(row[column])
    except KeyError:
        return None


def rows_from_frames(income, balance, trailing_pe=None):
    """Combine Yahoo's income statement and balance sheet into one row per year."""
    revenue_row = _find_row(income, REVENUE_LABELS)
    profit_row = _find_row(income, PROFIT_LABELS)
    debt_row = _find_row(balance, DEBT_LABELS)
    equity_row = _find_row(balance, EQUITY_LABELS)

    periods = set()
    for frame in (income, balance):
        if frame is not None and len(frame) > 0:
            periods.update(frame.columns)

    rows = []
    for period in sorted(periods):
        revenue = _value(revenue_row, period)
        profit = _value(profit_row, period)
        debt = _value(debt_row, period)
        equity = _value(equity_row, period)

        debt_to_equity = None
        roe = None
        if equity is not None and equity > 0:  # ratios mean nothing on zero or negative equity
            if debt is not None:
                debt_to_equity = debt / equity
            if profit is not None:
                roe = profit / equity * 100

        if all(item is None for item in (revenue, profit, debt_to_equity, roe)):
            continue
        rows.append(
            {
                "period_end": period.date(),
                "revenue": _crore(revenue),
                "net_profit": _crore(profit),
                "debt_to_equity": debt_to_equity,
                "roe": roe,
                "promoter_holding_pct": None,
                "pe_ratio": None,
            }
        )

    if rows and trailing_pe is not None:
        rows[-1]["pe_ratio"] = trailing_pe  # today's P/E belongs to the latest year only
    return rows


class YahooFundamentalsSource(FundamentalsSource):
    name = "yahoo_finance"

    def __init__(self, suffix=".NS"):
        self.suffix = suffix  # ".NS" = NSE, ".BO" = BSE

    def fetch_fundamentals(self, symbol):
        import yfinance  # imported here so the rest of the app works without it

        ticker = yfinance.Ticker(symbol + self.suffix)
        income = ticker.income_stmt
        balance = ticker.balance_sheet
        try:
            trailing_pe = _number(ticker.info.get("trailingPE"))
        except Exception:  # P/E is nice to have; do not fail the whole company over it
            trailing_pe = None
        return rows_from_frames(income, balance, trailing_pe)
