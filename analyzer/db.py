"""Database tables for the Indian stock analyzer.

Uses SQLAlchemy so the same code runs on SQLite today and PostgreSQL later.
Switch databases by setting the DATABASE_URL environment variable.
"""

import os
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Optional

from sqlalchemy import (
    BigInteger,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
    create_engine,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship, sessionmaker

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_URL = f"sqlite:///{PROJECT_ROOT / 'data' / 'analyzer.db'}"
DATABASE_URL = os.getenv("DATABASE_URL", DEFAULT_URL)


def _now() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class Company(Base):
    """One listed company, e.g. RELIANCE on NSE."""

    __tablename__ = "companies"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    symbol: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(200))
    sector: Mapped[Optional[str]] = mapped_column(String(100))
    index_name: Mapped[Optional[str]] = mapped_column(String(50))  # e.g. "NIFTY 100"

    prices: Mapped[list["PriceDaily"]] = relationship(back_populates="company")
    fundamentals: Mapped[list["Fundamental"]] = relationship(back_populates="company")
    scores: Mapped[list["Score"]] = relationship(back_populates="company")


class PriceDaily(Base):
    """Raw end-of-day price for one stock on one date."""

    __tablename__ = "prices_daily"
    __table_args__ = (UniqueConstraint("company_id", "trade_date", name="uq_price_company_date"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), index=True)
    trade_date: Mapped[date] = mapped_column(Date)
    open: Mapped[Optional[float]] = mapped_column(Float)
    high: Mapped[Optional[float]] = mapped_column(Float)
    low: Mapped[Optional[float]] = mapped_column(Float)
    close: Mapped[Optional[float]] = mapped_column(Float)
    volume: Mapped[Optional[int]] = mapped_column(BigInteger)
    source: Mapped[str] = mapped_column(String(50))  # where the number came from
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    company: Mapped[Company] = relationship(back_populates="prices")


class Fundamental(Base):
    """Raw company financials for one reporting period."""

    __tablename__ = "fundamentals"
    __table_args__ = (UniqueConstraint("company_id", "period_end", name="uq_fund_company_period"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), index=True)
    period_end: Mapped[date] = mapped_column(Date)
    revenue: Mapped[Optional[float]] = mapped_column(Float)
    net_profit: Mapped[Optional[float]] = mapped_column(Float)
    debt_to_equity: Mapped[Optional[float]] = mapped_column(Float)
    roe: Mapped[Optional[float]] = mapped_column(Float)  # percent
    promoter_holding_pct: Mapped[Optional[float]] = mapped_column(Float)
    pe_ratio: Mapped[Optional[float]] = mapped_column(Float)
    source: Mapped[str] = mapped_column(String(50))
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    company: Mapped[Company] = relationship(back_populates="fundamentals")


class Score(Base):
    """Computed result. Kept separate from raw data and never overwritten:
    each scoring run adds new rows with its own run_date."""

    __tablename__ = "scores"
    __table_args__ = (UniqueConstraint("company_id", "run_date", name="uq_score_company_run"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), index=True)
    run_date: Mapped[date] = mapped_column(Date, index=True)
    growth_score: Mapped[Optional[float]] = mapped_column(Float)
    health_score: Mapped[Optional[float]] = mapped_column(Float)
    efficiency_score: Mapped[Optional[float]] = mapped_column(Float)
    ownership_score: Mapped[Optional[float]] = mapped_column(Float)
    valuation_score: Mapped[Optional[float]] = mapped_column(Float)
    total_score: Mapped[Optional[float]] = mapped_column(Float)
    rank: Mapped[Optional[int]] = mapped_column(Integer)

    company: Mapped[Company] = relationship(back_populates="scores")


def get_engine(url: str = DATABASE_URL):
    if url.startswith("sqlite:///"):
        Path(url.removeprefix("sqlite:///")).parent.mkdir(parents=True, exist_ok=True)
    return create_engine(url)


def init_db(url: str = DATABASE_URL):
    """Create all tables if they do not exist yet."""
    engine = get_engine(url)
    Base.metadata.create_all(engine)
    return engine


def get_session_factory(url: str = DATABASE_URL):
    return sessionmaker(bind=get_engine(url))


if __name__ == "__main__":
    engine = init_db()
    print(f"Database ready: {engine.url}")
