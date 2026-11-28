"""Loaders: take what a data plug returns and save it in the database.

They are safe to run again and again: existing rows are updated or skipped,
never duplicated.
"""

import time
from datetime import datetime, timezone

from .db import Company, Fundamental, PriceDaily

FUNDAMENTAL_FIELDS = (
    "revenue",
    "net_profit",
    "debt_to_equity",
    "roe",
    "promoter_holding_pct",
    "pe_ratio",
)


def load_universe(session, source):
    """Save the stock list. Returns {"added": n, "updated": n}."""
    added = 0
    updated = 0
    for row in source.fetch_companies():
        company = session.query(Company).filter_by(symbol=row["symbol"]).one_or_none()
        if company is None:
            session.add(
                Company(
                    symbol=row["symbol"],
                    name=row["name"],
                    sector=row.get("sector"),
                    index_name=row.get("index_name"),
                )
            )
            added += 1
        else:
            company.name = row["name"]
            company.sector = row.get("sector")
            company.index_name = row.get("index_name")
            updated += 1
    session.commit()
    return {"added": added, "updated": updated}


def load_prices(session, source, companies, start, end, pause=0.3, log=None):
    """Fetch and save daily prices for each company.

    One company failing never stops the others. Returns
    {"inserted": n, "empty": [symbols], "failed": [(symbol, error text)]}.
    """
    inserted = 0
    empty = []
    failed = []
    for index, company in enumerate(companies):
        try:
            rows = source.fetch_prices(company.symbol, start, end)
            if not rows:
                empty.append(company.symbol)
            else:
                known_dates = {
                    trade_date
                    for (trade_date,) in session.query(PriceDaily.trade_date).filter_by(
                        company_id=company.id
                    )
                }
                new_rows = [row for row in rows if row["trade_date"] not in known_dates]
                for row in new_rows:
                    session.add(
                        PriceDaily(
                            company_id=company.id,
                            trade_date=row["trade_date"],
                            open=row.get("open"),
                            high=row.get("high"),
                            low=row.get("low"),
                            close=row.get("close"),
                            volume=row.get("volume"),
                            source=source.name,
                        )
                    )
                session.commit()
                inserted += len(new_rows)
                if log:
                    log("{}: {} new rows".format(company.symbol, len(new_rows)))
        except Exception as error:  # keep going; report at the end
            session.rollback()
            failed.append((company.symbol, str(error)))
            if log:
                log("{}: FAILED ({})".format(company.symbol, error))
        if pause and index < len(companies) - 1:
            time.sleep(pause)  # be polite to the data provider
    return {"inserted": inserted, "empty": empty, "failed": failed}


def load_fundamentals(session, source, companies, pause=0.5, log=None):
    """Fetch and save yearly financials for each company.

    Unlike prices, numbers here can be restated, so an existing year is updated.
    A field the plug does not provide (None) never wipes a value that another
    plug saved earlier. Returns {"saved": n, "empty": [symbols], "failed": [(symbol, error)]}.
    """
    saved = 0
    empty = []
    failed = []
    for index, company in enumerate(companies):
        try:
            rows = source.fetch_fundamentals(company.symbol)
            if not rows:
                empty.append(company.symbol)
            else:
                existing = {
                    record.period_end: record
                    for record in session.query(Fundamental).filter_by(company_id=company.id)
                }
                now = datetime.now(timezone.utc)
                for row in rows:
                    record = existing.get(row["period_end"])
                    if record is None:
                        record = Fundamental(
                            company_id=company.id, period_end=row["period_end"], source=source.name
                        )
                        session.add(record)
                    for field in FUNDAMENTAL_FIELDS:
                        if row.get(field) is not None:
                            setattr(record, field, row[field])
                    record.source = source.name
                    record.fetched_at = now
                session.commit()
                saved += len(rows)
                if log:
                    log("{}: {} years saved".format(company.symbol, len(rows)))
        except Exception as error:  # keep going; report at the end
            session.rollback()
            failed.append((company.symbol, str(error)))
            if log:
                log("{}: FAILED ({})".format(company.symbol, error))
        if pause and index < len(companies) - 1:
            time.sleep(pause)
    return {"saved": saved, "empty": empty, "failed": failed}
