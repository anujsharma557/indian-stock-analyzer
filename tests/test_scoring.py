"""Offline tests for the scoring rules and the database connection. No internet needed."""

import unittest
from datetime import date

from sqlalchemy.orm import Session

from analyzer.db import Company, Fundamental, Score, init_db
from analyzer.scoring import (
    WEIGHT_PRESETS,
    category_scores,
    compute_metrics,
    evaluate_universe,
    explain,
    scale,
    total_score,
)
from analyzer.scoring_runner import save_scores, score_all


def make_rows(revenues, profits, debt=0.3, roe=18.0, promoter=None, pe=None):
    rows = []
    for index, (revenue, profit) in enumerate(zip(revenues, profits)):
        rows.append(
            {
                "period_end": date(2022 + index, 3, 31),
                "revenue": revenue,
                "net_profit": profit,
                "debt_to_equity": debt,
                "roe": roe,
                "promoter_holding_pct": promoter,
                "pe_ratio": pe if index == len(revenues) - 1 else None,
            }
        )
    return rows


def company(symbol, rows, sector="IT"):
    return {"symbol": symbol, "name": symbol + " Ltd", "sector": sector, "rows": rows}


class ScaleTests(unittest.TestCase):
    def test_straight_line_between_anchors(self):
        self.assertEqual(scale(10, 0, 20), 50.0)
        self.assertEqual(scale(-5, 0, 20), 0.0)  # below worst is capped
        self.assertEqual(scale(99, 0, 20), 100.0)  # above best is capped

    def test_lower_is_better_anchors(self):
        self.assertEqual(scale(2.0, 2.0, 0.2), 0.0)
        self.assertEqual(scale(0.2, 2.0, 0.2), 100.0)
        self.assertIsNone(scale(None, 0, 1))


class TotalScoreTests(unittest.TestCase):
    def test_missing_category_is_skipped_not_zeroed(self):
        weights = WEIGHT_PRESETS["balanced"]
        scores = {"growth": 80, "health": 80, "efficiency": 80, "valuation": 80, "ownership": None}
        total, coverage = total_score(scores, weights)
        self.assertAlmostEqual(total, 80.0)
        self.assertAlmostEqual(coverage, 0.9)

    def test_too_few_categories_means_no_rank(self):
        total, coverage = total_score(
            {"growth": 90, "health": None, "efficiency": None, "valuation": None, "ownership": None},
            WEIGHT_PRESETS["balanced"],
        )
        self.assertIsNone(total)

    def test_every_preset_sums_to_one(self):
        for name, weights in WEIGHT_PRESETS.items():
            self.assertAlmostEqual(sum(weights.values()), 1.0, msg=name)


class MetricsTests(unittest.TestCase):
    def test_growth_rate_is_per_year(self):
        rows = make_rows([100, 110, 121, 133.1], [10, 11, 12.1, 13.31])
        metrics = compute_metrics(rows)
        self.assertAlmostEqual(metrics["revenue_cagr"], 0.10, places=2)
        self.assertEqual(metrics["profitable_years"], 4)

    def test_loss_making_company_gets_no_growth_credit_for_profit(self):
        metrics = compute_metrics(make_rows([100, 120], [5, -3]))
        self.assertIsNone(metrics["profit_cagr"])
        scores = category_scores(metrics)
        self.assertIsNotNone(scores["growth"])  # revenue part still counts
        self.assertLess(scores["growth"], 60)

    def test_banks_are_not_judged_on_debt(self):
        bank = compute_metrics(make_rows([100, 110], [10, 11], debt=8.0), sector="FINANCIAL SERVICES")
        other = compute_metrics(make_rows([100, 110], [10, 11], debt=8.0), sector="IT")
        self.assertIsNotNone(category_scores(other)["health"])
        self.assertEqual(category_scores(bank)["health"], 100.0)  # only profit consistency counts


class RankingTests(unittest.TestCase):
    def setUp(self):
        self.good = company("GOOD", make_rows([100, 120, 145, 175], [10, 13, 17, 22], debt=0.2, roe=22, pe=15))
        self.weak = company("WEAK", make_rows([100, 100, 98, 95], [10, 6, 2, -4], debt=1.9, roe=3, pe=60))
        self.mid = company("MID", make_rows([100, 108, 116, 125], [10, 11, 12, 13], debt=0.8, roe=12, pe=25))
        self.peer = company("PEER", make_rows([100, 105, 110, 116], [10, 10.5, 11, 11.6], debt=0.7, roe=11, pe=28))

    def test_better_company_ranks_higher_and_ranks_are_consecutive(self):
        results = evaluate_universe([self.weak, self.good, self.mid, self.peer])
        order = [result["symbol"] for result in results]
        self.assertEqual(order[0], "GOOD")
        self.assertEqual(order[-1], "WEAK")
        self.assertEqual([result["rank"] for result in results], [1, 2, 3, 4])

    def test_company_with_too_little_data_is_listed_last_and_unranked(self):
        sparse = company("SPARSE", [{"period_end": date(2025, 3, 31), "revenue": 100.0, "net_profit": None,
                                     "debt_to_equity": None, "roe": None, "promoter_holding_pct": None,
                                     "pe_ratio": None}])
        results = evaluate_universe([self.good, self.mid, self.peer, sparse])
        self.assertEqual(results[-1]["symbol"], "SPARSE")
        self.assertIsNone(results[-1]["rank"])
        self.assertIsNone(results[-1]["total"])

    def test_same_input_gives_same_output(self):
        universe = [self.good, self.weak, self.mid, self.peer]
        first = [(r["symbol"], r["total"]) for r in evaluate_universe(universe)]
        second = [(r["symbol"], r["total"]) for r in evaluate_universe(universe)]
        self.assertEqual(first, second)

    def test_profile_changes_the_weighting(self):
        cheap = company("CHEAP", make_rows([100, 101, 102, 103], [10, 10.1, 10.2, 10.3], debt=0.5, roe=12, pe=8))
        fast = company("FAST", make_rows([100, 140, 200, 290], [10, 15, 24, 40], debt=0.5, roe=12, pe=60))
        filler = [self.mid, self.peer]
        by_growth = evaluate_universe([cheap, fast] + filler, "growth")
        by_value = evaluate_universe([cheap, fast] + filler, "value")
        position = lambda results, symbol: [r["symbol"] for r in results].index(symbol)
        self.assertLess(position(by_growth, "FAST"), position(by_growth, "CHEAP"))
        self.assertLess(position(by_value, "CHEAP"), position(by_value, "FAST"))

    def test_unknown_profile_is_rejected(self):
        with self.assertRaises(ValueError):
            evaluate_universe([self.good], "yolo")

    def test_explanations_use_real_numbers_and_flag_missing_data(self):
        results = evaluate_universe([self.good, self.weak, self.mid, self.peer])
        by_symbol = {r["symbol"]: r for r in results}
        good = explain(by_symbol["GOOD"])
        self.assertTrue(any("average ROE 22%" in text for text in good["strengths"]))
        self.assertTrue(any("promoter holding" in text for text in good["risks"]))  # no data yet
        weak = explain(by_symbol["WEAK"])
        self.assertTrue(any("not positive" in text for text in weak["risks"]))
        self.assertTrue(any("debt-to-equity 1.90" in text for text in weak["risks"]))


class DatabaseTests(unittest.TestCase):
    def setUp(self):
        self.engine = init_db("sqlite:///:memory:")
        self.session = Session(self.engine)
        self.addCleanup(self.session.close)
        for symbol, revenues, profits in (
            ("AAA", [100, 120, 145, 175], [10, 13, 17, 22]),
            ("BBB", [100, 105, 110, 116], [10, 10.5, 11, 11.6]),
            ("CCC", [100, 100, 98, 95], [10, 6, 2, -4]),
        ):
            record = Company(symbol=symbol, name=symbol, sector="IT")
            self.session.add(record)
            self.session.flush()
            for row in make_rows(revenues, profits, pe=20):
                self.session.add(Fundamental(company_id=record.id, source="test", **row))
        self.session.add(Company(symbol="NODATA", name="No data"))  # no financials at all
        self.session.commit()

    def test_scores_are_saved_per_date_and_history_is_kept(self):
        results = score_all(self.session)
        self.assertEqual(len(results), 3)  # the company with no financials is not scored
        self.assertEqual(save_scores(self.session, results, run_date=date(2026, 11, 5)), 3)
        self.assertEqual(save_scores(self.session, results, run_date=date(2026, 11, 5)), 3)  # same day: replaced
        self.assertEqual(self.session.query(Score).count(), 3)
        save_scores(self.session, results, run_date=date(2026, 11, 6))  # new day: history kept
        self.assertEqual(self.session.query(Score).count(), 6)
        best = self.session.query(Score).filter_by(rank=1, run_date=date(2026, 11, 6)).one()
        self.assertEqual(best.company.symbol, "AAA")


if __name__ == "__main__":
    unittest.main()
