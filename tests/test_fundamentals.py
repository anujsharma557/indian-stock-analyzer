"""Offline tests for the fundamentals plug and loader. No internet needed."""

import unittest
from datetime import date

from sqlalchemy.orm import Session

from analyzer.db import Company, Fundamental, init_db
from analyzer.loaders import load_fundamentals
from analyzer.sources.base import FundamentalsSource

try:
    import pandas
except ImportError:  # the conversion tests are skipped without pandas
    pandas = None

CRORE = 1e7


def _frames():
    y24, y25 = pandas.Timestamp("2024-03-31"), pandas.Timestamp("2025-03-31")
    income = pandas.DataFrame(
        {
            y24: {"Total Revenue": 800 * CRORE, "Net Income": 80 * CRORE},
            y25: {"Total Revenue": 1000 * CRORE, "Net Income": 100 * CRORE},
        }
    )
    balance = pandas.DataFrame(
        {
            y24: {"Total Debt": 200 * CRORE, "Stockholders Equity": 400 * CRORE},
            y25: {"Total Debt": 250 * CRORE, "Stockholders Equity": 500 * CRORE},
        }
    )
    return income, balance


@unittest.skipIf(pandas is None, "pandas not installed")
class FrameConversionTests(unittest.TestCase):
    def test_calculates_crore_ratios_and_latest_pe(self):
        from analyzer.sources.yahoo_fundamentals import rows_from_frames

        income, balance = _frames()
        rows = rows_from_frames(income, balance, trailing_pe=25.0)
        self.assertEqual([row["period_end"] for row in rows], [date(2024, 3, 31), date(2025, 3, 31)])
        latest = rows[-1]
        self.assertAlmostEqual(latest["revenue"], 1000.0)  # rupees crore
        self.assertAlmostEqual(latest["net_profit"], 100.0)
        self.assertAlmostEqual(latest["debt_to_equity"], 0.5)
        self.assertAlmostEqual(latest["roe"], 20.0)
        self.assertEqual(latest["pe_ratio"], 25.0)
        self.assertIsNone(rows[0]["pe_ratio"])  # P/E only on the latest year
        self.assertIsNone(latest["promoter_holding_pct"])

    def test_missing_equity_row_leaves_ratios_empty(self):
        from analyzer.sources.yahoo_fundamentals import rows_from_frames

        income, balance = _frames()
        balance = balance.drop(index="Stockholders Equity")
        rows = rows_from_frames(income, balance)
        self.assertIsNone(rows[-1]["debt_to_equity"])
        self.assertIsNone(rows[-1]["roe"])
        self.assertAlmostEqual(rows[-1]["revenue"], 1000.0)

    def test_negative_equity_gives_no_ratios(self):
        from analyzer.sources.yahoo_fundamentals import rows_from_frames

        income, balance = _frames()
        balance.loc["Stockholders Equity"] = [-1.0, -1.0]
        rows = rows_from_frames(income, balance)
        self.assertIsNone(rows[-1]["roe"])
        self.assertIsNone(rows[-1]["debt_to_equity"])

    def test_empty_input_gives_no_rows(self):
        from analyzer.sources.yahoo_fundamentals import rows_from_frames

        self.assertEqual(rows_from_frames(None, None), [])
        self.assertEqual(rows_from_frames(pandas.DataFrame(), pandas.DataFrame()), [])


class FakeFundamentals(FundamentalsSource):
    name = "fake_fundamentals"

    def fetch_fundamentals(self, symbol):
        if symbol == "BROKEN":
            raise RuntimeError("provider down")
        if symbol == "EMPTY":
            return []
        return [
            {"period_end": date(2024, 3, 31), "revenue": 800.0, "net_profit": 80.0,
             "debt_to_equity": 0.5, "roe": 20.0, "promoter_holding_pct": None, "pe_ratio": None},
            {"period_end": date(2025, 3, 31), "revenue": 1000.0, "net_profit": 100.0,
             "debt_to_equity": 0.5, "roe": 20.0, "promoter_holding_pct": None, "pe_ratio": 25.0},
        ]


class FundamentalsLoaderTests(unittest.TestCase):
    def setUp(self):
        engine = init_db("sqlite:///:memory:")
        self.session = Session(engine)
        self.addCleanup(self.session.close)
        for symbol in ("TCS", "BROKEN", "EMPTY"):
            self.session.add(Company(symbol=symbol, name=symbol))
        self.session.commit()
        self.companies = self.session.query(Company).order_by(Company.symbol).all()

    def test_saves_updates_without_duplicates_and_survives_failures(self):
        first = load_fundamentals(self.session, FakeFundamentals(), self.companies, pause=0)
        self.assertEqual(first["saved"], 2)
        self.assertEqual(first["empty"], ["EMPTY"])
        self.assertEqual([symbol for symbol, _ in first["failed"]], ["BROKEN"])

        load_fundamentals(self.session, FakeFundamentals(), self.companies, pause=0)
        self.assertEqual(self.session.query(Fundamental).count(), 2)  # no duplicates

    def test_missing_field_does_not_wipe_value_from_another_plug(self):
        load_fundamentals(self.session, FakeFundamentals(), self.companies, pause=0)
        record = self.session.query(Fundamental).filter_by(period_end=date(2025, 3, 31)).one()
        record.promoter_holding_pct = 50.0  # pretend a different plug filled this in
        self.session.commit()

        load_fundamentals(self.session, FakeFundamentals(), self.companies, pause=0)
        record = self.session.query(Fundamental).filter_by(period_end=date(2025, 3, 31)).one()
        self.assertEqual(record.promoter_holding_pct, 50.0)
        self.assertEqual(record.pe_ratio, 25.0)


if __name__ == "__main__":
    unittest.main()
