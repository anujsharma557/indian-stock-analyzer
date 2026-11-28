"""Offline tests: no internet needed. Run with:  python -m unittest discover -s tests -t ."""

import unittest
from datetime import date

from sqlalchemy.orm import Session

from analyzer.db import Company, PriceDaily, init_db
from analyzer.loaders import load_prices, load_universe
from analyzer.sources.base import PriceSource, UniverseSource
from analyzer.sources.nse_universe import parse_constituents_csv

SAMPLE_CSV = (
    "﻿Company Name,Industry,Symbol,Series,ISIN Code\n"
    "Reliance Industries Ltd.,OIL GAS & CONSUMABLE FUELS,RELIANCE,EQ,INE002A01018\n"
    "Tata Consultancy Services Ltd.,INFORMATION TECHNOLOGY,TCS,EQ,INE467B01029\n"
    "Dummy Row,DUMMY,DUMMYHDLVR,EQ,INE000000000\n"
    ",,,,\n"
)


class FakeUniverse(UniverseSource):
    name = "fake"

    def __init__(self, rows):
        self.rows = rows

    def fetch_companies(self):
        return self.rows


class FakePrices(PriceSource):
    name = "fake_prices"

    def fetch_prices(self, symbol, start, end):
        if symbol == "BROKEN":
            raise RuntimeError("provider down")
        if symbol == "EMPTY":
            return []
        return [
            {"trade_date": date(2026, 11, 2), "open": 1.0, "high": 2.0, "low": 0.5, "close": 1.5, "volume": 100},
            {"trade_date": date(2026, 11, 3), "open": 1.5, "high": 2.5, "low": 1.0, "close": 2.0, "volume": 200},
        ]


class LoaderTests(unittest.TestCase):
    def setUp(self):
        engine = init_db("sqlite:///:memory:")  # reuse this one engine: each new in-memory engine is a blank database
        self.session = Session(engine)
        self.addCleanup(self.session.close)

    def test_parse_skips_blank_and_dummy_rows(self):
        rows = parse_constituents_csv(SAMPLE_CSV, "NIFTY 100")
        self.assertEqual([row["symbol"] for row in rows], ["RELIANCE", "TCS"])
        self.assertEqual(rows[0]["sector"], "OIL GAS & CONSUMABLE FUELS")
        self.assertEqual(rows[0]["index_name"], "NIFTY 100")

    def test_load_universe_is_repeatable(self):
        source = FakeUniverse(parse_constituents_csv(SAMPLE_CSV, "NIFTY 100"))
        self.assertEqual(load_universe(self.session, source), {"added": 2, "updated": 0})
        self.assertEqual(load_universe(self.session, source), {"added": 0, "updated": 2})
        self.assertEqual(self.session.query(Company).count(), 2)

    def test_load_prices_no_duplicates_and_survives_failures(self):
        for symbol in ("TCS", "BROKEN", "EMPTY"):
            self.session.add(Company(symbol=symbol, name=symbol))
        self.session.commit()
        companies = self.session.query(Company).order_by(Company.symbol).all()

        first = load_prices(self.session, FakePrices(), companies, date(2026, 11, 1), date(2026, 11, 3), pause=0)
        self.assertEqual(first["inserted"], 2)
        self.assertEqual(first["empty"], ["EMPTY"])
        self.assertEqual([symbol for symbol, _ in first["failed"]], ["BROKEN"])

        second = load_prices(self.session, FakePrices(), companies, date(2026, 11, 1), date(2026, 11, 3), pause=0)
        self.assertEqual(second["inserted"], 0)
        self.assertEqual(self.session.query(PriceDaily).count(), 2)
        self.assertEqual(self.session.query(PriceDaily).first().source, "fake_prices")

    def test_yahoo_frame_conversion(self):
        try:
            import pandas
        except ImportError:
            self.skipTest("pandas not installed")
        from analyzer.sources.yahoo_prices import rows_from_frame

        frame = pandas.DataFrame(
            {
                "Open": [10.0, float("nan")],
                "High": [11.0, float("nan")],
                "Low": [9.0, float("nan")],
                "Close": [10.5, float("nan")],
                "Volume": [1000, 0],
            },
            index=pandas.to_datetime(["2026-11-02", "2026-11-03"]).tz_localize("Asia/Kolkata"),
        )
        rows = rows_from_frame(frame)
        self.assertEqual(len(rows), 1)  # the row with no close price is skipped
        self.assertEqual(rows[0]["trade_date"], date(2026, 11, 2))
        self.assertEqual(rows[0]["volume"], 1000)


if __name__ == "__main__":
    unittest.main()
