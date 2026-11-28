"""Price plug: daily prices from Yahoo Finance via the yfinance library.

Heads up: this is an unofficial source. It is free and easy, but it can change
or break without notice. Because it is a plug, you can replace it later with a
broker API without touching the rest of the app.
"""

from datetime import timedelta
import math

from .base import PriceSource


def _number(value):
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(number) else number


def rows_from_frame(frame):
    """Convert a yfinance history table into rows shaped like the PriceSource contract."""
    rows = []
    if frame is None or len(frame) == 0:
        return rows
    for timestamp, record in frame.iterrows():
        close = _number(record.get("Close"))
        if close is None:
            continue
        volume = _number(record.get("Volume"))
        rows.append(
            {
                "trade_date": timestamp.date(),
                "open": _number(record.get("Open")),
                "high": _number(record.get("High")),
                "low": _number(record.get("Low")),
                "close": close,
                "volume": int(volume) if volume is not None else None,
            }
        )
    return rows


class YahooPriceSource(PriceSource):
    name = "yahoo_finance"

    def __init__(self, suffix=".NS"):
        self.suffix = suffix  # ".NS" = NSE, ".BO" = BSE

    def fetch_prices(self, symbol, start, end):
        import yfinance  # imported here so the rest of the app works without it

        ticker = yfinance.Ticker(symbol + self.suffix)
        # yfinance treats the end date as exclusive, so add one day to include it
        frame = ticker.history(
            start=start.isoformat(),
            end=(end + timedelta(days=1)).isoformat(),
            auto_adjust=False,
        )
        return rows_from_frame(frame)
