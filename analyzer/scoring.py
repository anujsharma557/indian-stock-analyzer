"""Scoring rules for the stock ranking.

Everything here is plain arithmetic on numbers: no database and no AI. The same
inputs always give the same ranking, and every score can be checked by hand.

Each company gets five scores from 0 (worst) to 100 (best):

  growth      how fast revenue and profit grew per year
  health      low debt, and profit in most years
  efficiency  average return on equity (ROE)
  ownership   promoter holding (skipped while that data is missing)
  valuation   P/E compared with the median of similar companies

Each score is a straight line between a "worst" and a "best" anchor, defined in
the constants below. Change a constant and the whole ranking follows.
"""

from statistics import median

CATEGORIES = ("growth", "health", "efficiency", "ownership", "valuation")

# How much each check counts. Each profile adds up to 1.0.
WEIGHT_PRESETS = {
    "balanced": {"growth": 0.30, "health": 0.20, "efficiency": 0.20, "valuation": 0.20, "ownership": 0.10},
    "growth": {"growth": 0.45, "health": 0.15, "efficiency": 0.20, "valuation": 0.10, "ownership": 0.10},
    "value": {"growth": 0.15, "health": 0.20, "efficiency": 0.20, "valuation": 0.35, "ownership": 0.10},
    "safe": {"growth": 0.15, "health": 0.40, "efficiency": 0.20, "valuation": 0.15, "ownership": 0.10},
}

# Button label and one-line description for each profile (used by the web page).
PROFILE_INFO = {
    "balanced": ("Balanced", "An even mix of growth, health, returns and price."),
    "growth": ("Growth", "Favours companies whose revenue and profit are growing fast."),
    "value": ("Value", "Favours companies that look cheap compared with similar ones."),
    "safe": ("Safe", "Favours low debt and steady profits."),
}

# (worst, best): at "worst" the score is 0, at "best" it is 100, linear in between.
REVENUE_CAGR = (0.0, 0.15)  # 0% a year .. 15% a year
PROFIT_CAGR = (0.0, 0.20)  # 0% a year .. 20% a year
DEBT_TO_EQUITY = (2.0, 0.2)  # 2.0 is worst, 0.2 is best
ROE = (5.0, 20.0)  # percent
PROMOTER_HOLDING = (25.0, 50.0)  # percent
PE_VS_MEDIAN = (1.5, 0.7)  # P/E as a multiple of the peer median

MIN_CATEGORIES = 3  # a stock needs at least this many scores to be ranked
MIN_PEERS = 3  # companies needed to trust a median P/E
ROE_YEARS = 4  # average ROE over up to this many latest years
HIGH_DEBT = 1.5  # debt-to-equity at or above this is always listed as a risk

# Banks and finance companies borrow by nature, so debt-to-equity says little.
LEVERAGE_EXEMPT_SECTORS = {"FINANCIAL SERVICES"}

DISCLAIMER = (
    "Ranked by fixed rules from public data (Yahoo Finance). This is information, "
    "not investment advice. Past results do not guarantee future results. "
    "Check each company's own filings before deciding."
)


def scale(value, worst, best):
    """Straight-line score from 0 to 100 between the worst and best anchors."""
    if value is None or worst == best:
        return None
    fraction = (value - worst) / (best - worst)
    return max(0.0, min(1.0, fraction)) * 100


def _mean(values):
    values = [value for value in values if value is not None]
    return sum(values) / len(values) if values else None


def _series(rows, field):
    return [(row["period_end"], row[field]) for row in rows if row.get(field) is not None]


def _cagr(series):
    """Yearly growth rate between the first and last value, or None if not meaningful."""
    if len(series) < 2:
        return None
    (first_date, first), (last_date, last) = series[0], series[-1]
    years = (last_date - first_date).days / 365.25
    if years < 1 or first <= 0 or last <= 0:
        return None
    return (last / first) ** (1 / years) - 1


def compute_metrics(rows, sector=None):
    """Turn a company's yearly rows into the handful of numbers the scores use."""
    rows = sorted(rows, key=lambda row: row["period_end"])
    revenue = _series(rows, "revenue")
    profit = _series(rows, "net_profit")
    debt = _series(rows, "debt_to_equity")
    roes = [value for _, value in _series(rows, "roe")][-ROE_YEARS:]
    promoter = _series(rows, "promoter_holding_pct")
    pe = _series(rows, "pe_ratio")
    span_dates = [row["period_end"] for row in rows]
    return {
        "years": round((span_dates[-1] - span_dates[0]).days / 365.25, 1) if len(span_dates) > 1 else 0,
        "revenue_cagr": _cagr(revenue),
        "profit_cagr": _cagr(profit),
        "latest_profit": profit[-1][1] if profit else None,
        "profitable_years": sum(1 for _, value in profit if value > 0),
        "profit_years": len(profit),
        "debt_to_equity": debt[-1][1] if debt else None,
        "avg_roe": _mean(roes),
        "promoter_holding": promoter[-1][1] if promoter else None,
        "pe": pe[-1][1] if pe else None,
        "leverage_exempt": (sector or "").upper() in LEVERAGE_EXEMPT_SECTORS,
        "pe_benchmark": None,
        "pe_benchmark_label": None,
    }


def category_scores(metrics):
    """The five 0-100 scores for one company. A score is None when its data is missing."""
    revenue_part = scale(metrics["revenue_cagr"], *REVENUE_CAGR)
    if metrics["latest_profit"] is not None and metrics["latest_profit"] <= 0:
        profit_part = 0.0  # a company that is not making a profit gets no credit for profit growth
    else:
        profit_part = scale(metrics["profit_cagr"], *PROFIT_CAGR)

    leverage = None
    if not metrics["leverage_exempt"]:
        leverage = scale(metrics["debt_to_equity"], *DEBT_TO_EQUITY)
    consistency = None
    if metrics["profit_years"] >= 2:
        consistency = metrics["profitable_years"] / metrics["profit_years"] * 100

    valuation = None
    pe, benchmark = metrics["pe"], metrics["pe_benchmark"]
    if pe is not None:
        if pe <= 0:
            valuation = 0.0
        elif benchmark:
            valuation = scale(pe / benchmark, *PE_VS_MEDIAN)

    return {
        "growth": _mean([revenue_part, profit_part]),
        "health": _mean([leverage, consistency]),
        "efficiency": scale(metrics["avg_roe"], *ROE),
        "ownership": scale(metrics["promoter_holding"], *PROMOTER_HOLDING),
        "valuation": valuation,
    }


def total_score(scores, weights, min_categories=MIN_CATEGORIES):
    """Weighted average of the scores that exist. Returns (total, coverage).

    Missing scores are left out and the remaining weights are scaled up to fill
    the gap. Coverage is the share of the weight that had data (1.0 = complete).
    """
    available = {name: score for name, score in scores.items() if score is not None and weights.get(name, 0) > 0}
    if len(available) < min_categories:
        return None, 0.0
    weight_sum = sum(weights[name] for name in available)
    total = sum(weights[name] * score for name, score in available.items()) / weight_sum
    return total, weight_sum / sum(weights.values())


def evaluate_universe(companies, preset="balanced"):
    """Score and rank every company.

    companies: list of {"symbol", "name", "sector", "rows": [yearly fundamentals], "company_id" (optional)}
    Returns result dicts, ranked ones first (best first), then the ones with too little data.
    """
    if preset not in WEIGHT_PRESETS:
        raise ValueError(
            "Unknown profile '{}'. Choose from: {}".format(preset, ", ".join(sorted(WEIGHT_PRESETS)))
        )
    weights = WEIGHT_PRESETS[preset]
    prepared = [(company, compute_metrics(company["rows"], company.get("sector"))) for company in companies]

    market_pes = [m["pe"] for _, m in prepared if m["pe"] is not None and m["pe"] > 0]
    sector_pes = {}
    for company, metrics in prepared:
        if metrics["pe"] is not None and metrics["pe"] > 0:
            sector_pes.setdefault(company.get("sector"), []).append(metrics["pe"])

    results = []
    for company, metrics in prepared:
        peers = sector_pes.get(company.get("sector"), [])
        if len(peers) >= MIN_PEERS:
            metrics["pe_benchmark"], metrics["pe_benchmark_label"] = median(peers), "sector"
        elif len(market_pes) >= MIN_PEERS:
            metrics["pe_benchmark"], metrics["pe_benchmark_label"] = median(market_pes), "market"
        scores = category_scores(metrics)
        total, coverage = total_score(scores, weights)
        results.append(
            {
                "company_id": company.get("company_id"),
                "symbol": company["symbol"],
                "name": company.get("name") or company["symbol"],
                "sector": company.get("sector"),
                "metrics": metrics,
                "scores": scores,
                "total": total,
                "coverage": coverage,
                "rank": None,
                "profile": preset,
            }
        )

    ranked = sorted((r for r in results if r["total"] is not None), key=lambda r: (-r["total"], r["symbol"]))
    for position, result in enumerate(ranked, start=1):
        result["rank"] = position
    unranked = sorted((r for r in results if r["total"] is None), key=lambda r: r["symbol"])
    return ranked + unranked


def _percent(rate):
    """+21% for normal rates, +0.3% for tiny ones (so we never print '-0%')."""
    value = rate * 100
    return "{:+.0f}%".format(value) if abs(value) >= 1 else "{:+.1f}%".format(value)


def _facts(category, metrics):
    """The real numbers behind one score, in words."""
    parts = []
    if category == "growth":
        if metrics["revenue_cagr"] is not None:
            parts.append("revenue {} a year".format(_percent(metrics["revenue_cagr"])))
        if metrics["profit_cagr"] is not None:
            parts.append("profit {} a year".format(_percent(metrics["profit_cagr"])))
        if metrics["years"]:
            parts.append("over {:.0f} years".format(metrics["years"]))
    elif category == "health":
        if not metrics["leverage_exempt"] and metrics["debt_to_equity"] is not None:
            parts.append("debt-to-equity {:.2f}".format(metrics["debt_to_equity"]))
        if metrics["profit_years"] >= 2:
            parts.append("profitable in {} of {} years".format(metrics["profitable_years"], metrics["profit_years"]))
    elif category == "efficiency":
        if metrics["avg_roe"] is not None:
            parts.append("average ROE {:.0f}%".format(metrics["avg_roe"]))
    elif category == "ownership":
        if metrics["promoter_holding"] is not None:
            parts.append("promoters hold {:.0f}%".format(metrics["promoter_holding"]))
    elif category == "valuation":
        if metrics["pe"] is not None:
            parts.append("P/E {:.0f}".format(metrics["pe"]))
            if metrics["pe_benchmark"]:
                parts.append("{} median {:.0f}".format(metrics["pe_benchmark_label"], metrics["pe_benchmark"]))
    return ", ".join(parts)


def facts_by_category(result):
    """For each check, the real numbers behind its score, in words (empty string if none)."""
    return {category: _facts(category, result["metrics"]) for category in CATEGORIES}


def explain(result):
    """Plain-English strengths and risks, built from the actual numbers (no AI)."""
    strengths, risks = [], []
    metrics = result["metrics"]
    for category in CATEGORIES:
        score = result["scores"][category]
        if score is None:
            continue
        facts = _facts(category, metrics)
        if not facts:
            continue
        if score >= 70:
            strengths.append("{} looks strong: {}".format(category.capitalize(), facts))
        elif score <= 40:
            risks.append("{} looks weak: {}".format(category.capitalize(), facts))

    # High debt is flagged on its own, because a good profit record can hide it inside the health score.
    debt = metrics["debt_to_equity"]
    already_flagged = any(text.startswith("Health") for text in risks)
    if not metrics["leverage_exempt"] and debt is not None and debt >= HIGH_DEBT and not already_flagged:
        risks.append("Debt is high: debt-to-equity {:.2f}".format(debt))
    if metrics["latest_profit"] is not None and metrics["latest_profit"] <= 0:
        risks.append("Latest yearly profit is not positive")
    missing = [name for name in CATEGORIES if result["scores"][name] is None]
    if result["total"] is None:
        risks.append("Not enough data to rank this company")
    elif missing:
        labels = ["promoter holding" if name == "ownership" else name for name in missing]
        risks.append("No data yet for: " + ", ".join(labels))
    return {"strengths": strengths, "risks": risks}
