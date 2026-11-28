import datetime as dt
import math
import pathlib

import pytest

from analyzer.market import analysis
from analyzer.market.report import build_market_report, render_text, save_report
from analyzer.sources.base import FiiDiiSource, PriceSource
from analyzer.sources.fii_dii import rows_from_csv_text, rows_from_nse_json


def series(kind, n=300):
    rows, day = [], dt.date(2026, 1, 1)
    for i in range(n):
        while day.weekday() >= 5:
            day += dt.timedelta(days=1)
        c = {"up": 100 + i * 0.5, "down": 300 - i * 0.5, "flat": 100.0}[kind] + (0.3 if i % 2 else 0)
        rows.append({"trade_date": day, "open": c, "high": c + 1, "low": c - 1, "close": c, "volume": 1})
        day += dt.timedelta(days=1)
    return rows


class Prices(PriceSource):
    name = "fake"

    def __init__(self, kinds, fail=()):
        self.kinds, self.fail = kinds, fail

    def fetch_prices(self, symbol, start, end):
        if symbol in self.fail:
            raise RuntimeError("boom")
        return series(self.kinds.get(symbol, "up"))


class Flows(FiiDiiSource):
    name = "f"

    def __init__(self, fail=False):
        self.fail = fail

    def fetch_flows(self):
        if self.fail:
            raise RuntimeError("blocked")
        d = dt.date(2026, 10, 1)
        return [{"date": d + dt.timedelta(days=k), "fii_buy": 1, "fii_sell": 1, "fii_net": -3000.0,
                 "dii_buy": 1, "dii_sell": 1, "dii_net": 3000.0} for k in range(5)]


def test_trend_labels():
    assert analysis.analyze_index("N", "^N", series("up"))["trend"]["label"] in ("Bullish", "Mildly bullish")
    assert analysis.analyze_index("N", "^N", series("down"))["trend"]["label"] in ("Bearish", "Mildly bearish")
    assert analysis.analyze_index("N", "^N", series("flat"))["trend"]["label"] in ("Neutral", "Mildly bullish", "Mildly bearish")


def test_too_little_data_is_not_ok():
    assert analysis.analyze_index("N", "^N", series("up", 10))["ok"] is False


def test_full_report_and_text(tmp_path):
    report = build_market_report(Prices({}), Flows())
    text = render_text(report)
    for heading in ("direction", "nifty 50", "bank nifty", "technical", "fii", "opportunit", "risk"):
        assert heading in text.lower()
    json_path, text_path = save_report(report, folder=tmp_path)
    assert pathlib.Path(json_path).exists() and pathlib.Path(text_path).exists()


def test_failing_sources_degrade():
    report = build_market_report(Prices({}, fail=("^NSEBANK",)), Flows(fail=True))
    assert report["banknifty"]["ok"] is False
    assert report["flows"]["ok"] is False
    assert report["problems"]
    assert "risk" in render_text(report).lower()


def test_flow_parsing():
    nse = [{"category": "DII", "date": "26-Nov-2026", "buyValue": "1,000", "sellValue": "400", "netValue": "600"},
           {"category": "FII/FPI", "date": "26-Nov-2026", "buyValue": "500", "sellValue": "900", "netValue": "-400"}]
    row = rows_from_nse_json(nse)[0]
    assert row["fii_net"] == -400 and row["dii_net"] == 600
    rows = rows_from_csv_text("date,fii_buy,fii_sell\n2026-11-26,500,900\n")
    assert rows[0]["fii_net"] == -400


def test_api_cache_refresh_and_error():
    from fastapi.testclient import TestClient
    from analyzer.web import create_app

    calls = []

    def builder():
        calls.append(1)
        return {"ok": True}

    client = TestClient(create_app("sqlite://", report_builder=builder, save_reports=False))
    client.get("/api/market-report"); client.get("/api/market-report")
    assert len(calls) == 1
    client.get("/api/market-report?refresh=true")
    assert len(calls) == 2

    def bad():
        raise RuntimeError("nope")

    bad_client = TestClient(create_app("sqlite://", report_builder=bad, save_reports=False))
    response = bad_client.get("/api/market-report")
    assert response.status_code == 502 and "nope" in response.json()["detail"]
    assert client.get("/market").status_code == 200


def test_page_never_uses_innerhtml():
    js = pathlib.Path(__file__).resolve().parents[1] / "analyzer" / "static" / "market.js"
    assert "innerHTML" not in js.read_text()
