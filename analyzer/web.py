"""The web app: a small JSON API plus the report page.

Start it with:   python -m analyzer.cli serve
Then open:       http://127.0.0.1:8000

The functions build_ranking() and build_company() only shape data, so they can be
tested without a web server. create_app() wraps them in FastAPI.
"""

import os
import threading
import time
from datetime import timezone
from pathlib import Path
from typing import Optional

from sqlalchemy import func

from .db import DATABASE_URL, Company, Fundamental, PriceDaily, get_session_factory, init_db
from .market.report import build_market_report, save_report
from .sources.fii_dii import CsvFiiDiiSource, NseFiiDiiSource
from .sources.yahoo_prices import YahooPriceSource
from .scoring import (
    CATEGORIES,
    DISCLAIMER,
    PROFILE_INFO,
    WEIGHT_PRESETS,
    explain,
    facts_by_category,
)
from .scoring_runner import score_all

STATIC_DIR = Path(__file__).resolve().parent / "static"
PRICE_POINTS = 260  # about one year of trading days
REPORT_CACHE_SECONDS = 900  # a fetched market report is reused for 15 minutes unless "Refresh" is pressed


def _round(value, digits=1):
    return None if value is None else round(value, digits)


def _iso(value):
    if value is None:
        return None
    if getattr(value, "tzinfo", 1) is None:  # SQLite hands back naive datetimes; we stored UTC
        value = value.replace(tzinfo=timezone.utc)
    return value.isoformat()


def profile_list():
    return [
        {
            "key": key,
            "label": PROFILE_INFO[key][0],
            "description": PROFILE_INFO[key][1],
            "weights": WEIGHT_PRESETS[key],
        }
        for key in PROFILE_INFO
    ]


def build_ranking(session, profile):
    """Everything the ranking page needs for one profile."""
    results = score_all(session, profile)
    ranked, unranked = [], []
    for result in results:
        if result["rank"] is None:
            unranked.append({"symbol": result["symbol"], "name": result["name"], "sector": result["sector"]})
            continue
        reasons = explain(result)
        ranked.append(
            {
                "rank": result["rank"],
                "symbol": result["symbol"],
                "name": result["name"],
                "sector": result["sector"],
                "total": _round(result["total"]),
                "coverage": _round(result["coverage"], 2),
                "scores": {name: _round(result["scores"][name]) for name in CATEGORIES},
                "facts": facts_by_category(result),
                "strengths": reasons["strengths"],
                "risks": reasons["risks"],
            }
        )
    return {
        "profile": profile,
        "counts": {"companies": len(results), "ranked": len(ranked), "skipped": len(unranked)},
        "financials_fetched_at": _iso(session.query(func.max(Fundamental.fetched_at)).scalar()),
        "latest_price_date": _iso(session.query(func.max(PriceDaily.trade_date)).scalar()),
        "ranked": ranked,
        "unranked": unranked,
        "disclaimer": DISCLAIMER,
    }


def build_company(session, symbol):
    """Yearly financials and about a year of closing prices for one company, or None."""
    company = session.query(Company).filter_by(symbol=symbol.upper()).one_or_none()
    if company is None:
        return None
    fundamentals = [
        {
            "period_end": record.period_end.isoformat(),
            "revenue": _round(record.revenue),
            "net_profit": _round(record.net_profit),
            "debt_to_equity": _round(record.debt_to_equity, 2),
            "roe": _round(record.roe),
            "promoter_holding_pct": _round(record.promoter_holding_pct),
            "pe_ratio": _round(record.pe_ratio),
        }
        for record in sorted(company.fundamentals, key=lambda record: record.period_end)
    ]
    newest_first = (
        session.query(PriceDaily)
        .filter(PriceDaily.company_id == company.id, PriceDaily.close.isnot(None))
        .order_by(PriceDaily.trade_date.desc())
        .limit(PRICE_POINTS)
        .all()
    )
    prices = [{"d": record.trade_date.isoformat(), "c": _round(record.close, 2)} for record in reversed(newest_first)]
    return {
        "symbol": company.symbol,
        "name": company.name,
        "sector": company.sector,
        "fundamentals": fundamentals,
        "prices": prices,
    }


def create_app(db_url: Optional[str] = None, report_builder=None, save_reports: bool = True):
    """report_builder: a function returning a market report dict. Tests pass a fake one;
    normally it fetches live data."""
    from fastapi import FastAPI, HTTPException
    from fastapi.responses import FileResponse, JSONResponse
    from fastapi.staticfiles import StaticFiles

    url = db_url or DATABASE_URL
    init_db(url)
    factory = get_session_factory(url)
    app = FastAPI(title="Indian Stock Analyzer")
    no_cache = {"Cache-Control": "no-store"}  # so reloaded data shows up straight away
    report_cache = {}
    report_lock = threading.Lock()

    def live_report():
        flow_file = os.getenv("FII_DII_FILE")
        flow_source = CsvFiiDiiSource(flow_file) if flow_file else NseFiiDiiSource()
        with factory() as session:
            report = build_market_report(YahooPriceSource(suffix=""), flow_source, session=session)
        if save_reports:
            try:
                save_report(report)
            except OSError:
                pass  # not being able to save a copy must not stop the page
        return report

    builder = report_builder or live_report

    @app.get("/api/market-report")
    def market_report(refresh: bool = False):
        with report_lock:  # two people pressing Refresh at once should not fetch twice
            cached = report_cache.get("value")
            if cached and not refresh and time.time() - cached[0] < REPORT_CACHE_SECONDS:
                return JSONResponse(cached[1], headers=no_cache)
            try:
                report = builder()
            except Exception as error:
                raise HTTPException(status_code=502, detail="Could not build the market report: {}".format(error))
            report_cache["value"] = (time.time(), report)
        return JSONResponse(report, headers=no_cache)

    @app.get("/market")
    def market_page():
        return FileResponse(STATIC_DIR / "market.html", headers=no_cache)

    @app.get("/api/profiles")
    def profiles():
        return JSONResponse(profile_list(), headers=no_cache)

    @app.get("/api/ranking")
    def ranking(profile: str = "balanced"):
        if profile not in WEIGHT_PRESETS:
            raise HTTPException(status_code=400, detail="Unknown style '{}'. Choose from: {}".format(
                profile, ", ".join(sorted(WEIGHT_PRESETS))))
        with factory() as session:
            return JSONResponse(build_ranking(session, profile), headers=no_cache)

    @app.get("/api/company/{symbol}")
    def company(symbol: str):
        with factory() as session:
            data = build_company(session, symbol)
        if data is None:
            raise HTTPException(status_code=404, detail="No company with symbol '{}'".format(symbol))
        return JSONResponse(data, headers=no_cache)

    @app.get("/")
    def index():
        return FileResponse(STATIC_DIR / "index.html", headers=no_cache)

    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
    return app
