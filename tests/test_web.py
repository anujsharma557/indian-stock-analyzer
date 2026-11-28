"""Tests for the web app's data builders and API. No internet needed."""

import os
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

from sqlalchemy.orm import Session

from analyzer.db import Company, Fundamental, PriceDaily, init_db
from analyzer.web import STATIC_DIR, build_company, build_ranking, profile_list
from tests.test_scoring import make_rows

try:
    from fastapi.testclient import TestClient
except ImportError:  # fastapi or httpx missing: the API tests are skipped
    TestClient = None


def seed(session):
    data = (
        ("AAA", [100, 120, 145, 175], [10, 13, 17, 22]),
        ("BBB", [100, 105, 110, 116], [10, 10.5, 11, 11.6]),
        ("CCC", [100, 100, 98, 95], [10, 6, 2, -4]),
    )
    for symbol, revenues, profits in data:
        company = Company(symbol=symbol, name=symbol + " Ltd", sector="IT")
        session.add(company)
        session.flush()
        for row in make_rows(revenues, profits, pe=20):
            session.add(Fundamental(company_id=company.id, source="test", **row))
        if symbol == "AAA":
            for offset in range(300):  # more days than the chart keeps
                session.add(PriceDaily(company_id=company.id, trade_date=date(2026, 1, 1) + timedelta(days=offset),
                                       close=100 + offset, source="test"))
    session.add(Company(symbol="NODATA", name="No data Ltd"))
    session.commit()


class BuilderTests(unittest.TestCase):
    def setUp(self):
        engine = init_db("sqlite:///:memory:")
        self.session = Session(engine)
        self.addCleanup(self.session.close)
        seed(self.session)

    def test_ranking_shape_and_order(self):
        data = build_ranking(self.session, "balanced")
        self.assertEqual([row["symbol"] for row in data["ranked"]], ["AAA", "BBB", "CCC"])
        self.assertEqual(data["counts"], {"companies": 3, "ranked": 3, "skipped": 0})
        first = data["ranked"][0]
        self.assertEqual(first["rank"], 1)
        self.assertEqual(set(first["scores"]), {"growth", "health", "efficiency", "ownership", "valuation"})
        self.assertIsNone(first["scores"]["ownership"])  # no promoter data yet
        self.assertIn("revenue", first["facts"]["growth"])
        self.assertTrue(any("promoter holding" in text for text in first["risks"]))
        self.assertIn("not investment advice", data["disclaimer"])

    def test_company_detail_has_yearly_rows_and_trimmed_prices(self):
        detail = build_company(self.session, "aaa")  # lower case is accepted
        self.assertEqual(detail["symbol"], "AAA")
        self.assertEqual(len(detail["fundamentals"]), 4)
        self.assertEqual(len(detail["prices"]), 260)
        self.assertLess(detail["prices"][0]["d"], detail["prices"][-1]["d"])  # oldest first
        self.assertEqual(detail["prices"][-1]["c"], 399.0)  # the newest close is kept

    def test_unknown_company_is_none_and_company_without_prices_is_fine(self):
        self.assertIsNone(build_company(self.session, "NOPE"))
        self.assertEqual(build_company(self.session, "BBB")["prices"], [])

    def test_profiles_list_matches_presets(self):
        keys = [item["key"] for item in profile_list()]
        self.assertEqual(sorted(keys), ["balanced", "growth", "safe", "value"])
        for item in profile_list():
            self.assertAlmostEqual(sum(item["weights"].values()), 1.0)


class StaticFileTests(unittest.TestCase):
    def test_page_never_builds_html_from_strings(self):
        script = (STATIC_DIR / "app.js").read_text(encoding="utf-8")
        self.assertNotIn("innerHTML", script)  # company names come from outside, so only text is ever inserted
        self.assertNotIn("insertAdjacentHTML", script)

    def test_page_loads_nothing_from_other_sites(self):
        for name in ("index.html", "style.css", "app.js"):
            text = (STATIC_DIR / name).read_text(encoding="utf-8")
            self.assertNotIn("http://", text.replace("http://www.w3.org/2000/svg", ""), name)
            self.assertNotIn("https://", text, name)


@unittest.skipIf(TestClient is None, "fastapi and httpx are not installed")
class ApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        url = "sqlite:///" + str(Path(cls.folder.name) / "test.db")
        engine = init_db(url)
        with Session(engine) as session:
            seed(session)
        engine.dispose()
        from analyzer.web import create_app

        cls.client = TestClient(create_app(url))

    @classmethod
    def tearDownClass(cls):
        cls.folder.cleanup()

    def test_home_page_and_assets_are_served(self):
        page = self.client.get("/")
        self.assertEqual(page.status_code, 200)
        self.assertIn("Indian Stock Analyzer", page.text)
        for path in ("/static/app.js", "/static/style.css"):
            self.assertEqual(self.client.get(path).status_code, 200, path)

    def test_profiles_endpoint(self):
        body = self.client.get("/api/profiles").json()
        self.assertEqual({item["key"] for item in body}, {"balanced", "growth", "value", "safe"})

    def test_ranking_endpoint_for_each_profile(self):
        for key in ("balanced", "growth", "value", "safe"):
            body = self.client.get("/api/ranking", params={"profile": key}).json()
            self.assertEqual(body["profile"], key)
            self.assertEqual(body["ranked"][0]["symbol"], "AAA")
        self.assertEqual(self.client.get("/api/ranking").json()["profile"], "balanced")  # default

    def test_bad_profile_is_a_clear_400(self):
        response = self.client.get("/api/ranking", params={"profile": "yolo"})
        self.assertEqual(response.status_code, 400)
        self.assertIn("Choose from", response.json()["detail"])

    def test_company_endpoint(self):
        body = self.client.get("/api/company/AAA").json()
        self.assertEqual(len(body["fundamentals"]), 4)
        self.assertEqual(self.client.get("/api/company/NOPE").status_code, 404)

    def test_api_answers_are_not_cached(self):
        self.assertEqual(self.client.get("/api/ranking").headers["cache-control"], "no-store")


if __name__ == "__main__":
    unittest.main()
