"""Connects the scoring rules to the database."""

from datetime import date

from .db import Company, Score
from .scoring import CATEGORIES, evaluate_universe

FUNDAMENTAL_FIELDS = (
    "period_end",
    "revenue",
    "net_profit",
    "debt_to_equity",
    "roe",
    "promoter_holding_pct",
    "pe_ratio",
)


def load_inputs(session):
    """Read every company that has yearly financials into plain dicts."""
    companies = []
    for company in session.query(Company).order_by(Company.symbol):
        rows = [
            {field: getattr(record, field) for field in FUNDAMENTAL_FIELDS}
            for record in sorted(company.fundamentals, key=lambda record: record.period_end)
        ]
        if not rows:
            continue
        companies.append(
            {
                "company_id": company.id,
                "symbol": company.symbol,
                "name": company.name,
                "sector": company.sector,
                "rows": rows,
            }
        )
    return companies


def score_all(session, preset="balanced"):
    """Score and rank everything in the database. Nothing is saved."""
    return evaluate_universe(load_inputs(session), preset)


def save_scores(session, results, run_date=None):
    """Save one row per company for this run date.

    Earlier dates are never touched, so you keep a history of how rankings changed.
    Running again on the same date replaces that date's rows.
    """
    run_date = run_date or date.today()
    saved = 0
    for result in results:
        if result["company_id"] is None:
            continue
        record = (
            session.query(Score).filter_by(company_id=result["company_id"], run_date=run_date).one_or_none()
        )
        if record is None:
            record = Score(company_id=result["company_id"], run_date=run_date)
            session.add(record)
        for category in CATEGORIES:
            setattr(record, category + "_score", result["scores"][category])
        record.total_score = result["total"]
        record.rank = result["rank"]
        saved += 1
    session.commit()
    return saved
