"""Contracts for data plugs.

Any data source (NSE, a broker API, a paid provider) is a plug if it follows
one of these shapes. The rest of the app only talks to these contracts, so you
can swap a source without touching the database or the scoring code.
"""

from abc import ABC, abstractmethod
from datetime import date


class PriceSource(ABC):
    name: str  # saved with every row so you always know where a number came from

    @abstractmethod
    def fetch_prices(self, symbol: str, start: date, end: date) -> list[dict]:
        """Return rows shaped like:
        {"trade_date": date, "open": float, "high": float,
         "low": float, "close": float, "volume": int}
        """


class FundamentalsSource(ABC):
    name: str

    @abstractmethod
    def fetch_fundamentals(self, symbol: str) -> list[dict]:
        """Return one row per reporting period shaped like:
        {"period_end": date, "revenue": float, "net_profit": float,
         "debt_to_equity": float, "roe": float,
         "promoter_holding_pct": float, "pe_ratio": float}
        """


class FiiDiiSource(ABC):
    name: str

    @abstractmethod
    def fetch_flows(self) -> list:
        """Return daily FII and DII cash-market flows in rupees crore, one row per day:
        {"date": date, "fii_buy": float, "fii_sell": float, "fii_net": float,
         "dii_buy": float, "dii_sell": float, "dii_net": float}
        Any value the source does not have is None.
        """


class UniverseSource(ABC):
    name: str

    @abstractmethod
    def fetch_companies(self) -> list[dict]:
        """Return the stock universe, e.g. the Nifty 100, as rows shaped like:
        {"symbol": str, "name": str, "sector": str, "index_name": str}
        """
