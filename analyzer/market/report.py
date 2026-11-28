"""Builds the daily market report (seven sections), prints it as text, and saves it.

The sections, in your order:
  1 Market direction   2 Nifty 50   3 Bank Nifty   4 Technical indicators
  5 FII / DII activity   6 Trading opportunities   7 Risk assessment

If one source fails, that section says so and the rest of the report still builds.
"""

import json
from datetime import datetime, time, timedelta, timezone

from ..db import PROJECT_ROOT
from . import analysis

NIFTY = ("Nifty 50", "^NSEI")
BANK_NIFTY = ("Bank Nifty", "^NSEBANK")
INDIA_VIX = "^INDIAVIX"
HISTORY_DAYS = 420  # about 290 trading days: enough for a 200-day average
IST = timezone(timedelta(hours=5, minutes=30))
MARKET_CLOSE = time(15, 45)  # a little after the 3:30 pm close, so final prices are in
REPORT_DIR = PROJECT_ROOT / "data" / "reports"

DISCLAIMER = (
    "Rule-based observations from public data (Yahoo Finance and NSE), for education only. "
    "This is not investment advice or a recommendation to buy or sell. Data can be late or wrong, "
    "and any setup can fail. Talk to a SEBI-registered adviser before trading."
)


def quality_watchlist(session, count=3):
    """Top fundamentally ranked stocks from the stock ranking, if its data is loaded."""
    if session is None:
        return []
    try:
        from ..scoring_runner import score_all

        results = score_all(session, "balanced")
    except Exception:
        return []
    ranked = [r for r in results if r["rank"] is not None]
    return [
        {"symbol": r["symbol"], "name": r["name"], "sector": r["sector"], "score": round(r["total"], 1)}
        for r in ranked[:count]
    ]


def build_market_report(price_source, flow_source=None, session=None, now=None):
    now = now or datetime.now(IST)
    today = now.date()
    start = today - timedelta(days=HISTORY_DAYS)
    problems, notes = [], []

    def prices(label, symbol):
        try:
            return price_source.fetch_prices(symbol, start, today)
        except Exception as error:  # one failing source must not stop the report
            problems.append("{} prices: {}".format(label, error))
            return []

    nifty = analysis.analyze_index(NIFTY[0], NIFTY[1], prices(*NIFTY))
    bank = analysis.analyze_index(BANK_NIFTY[0], BANK_NIFTY[1], prices(*BANK_NIFTY))
    vix = analysis.analyze_vix(prices("India VIX", INDIA_VIX))
    for metrics in (nifty, bank):
        if not metrics["ok"] and not any(metrics["name"] in p for p in problems):
            problems.append("{}: {}".format(metrics["name"], metrics["reason"]))

    if flow_source is None:
        flows = {"ok": False, "reason": "No FII/DII source was set up."}
    else:
        try:
            flows = analysis.analyze_flows(flow_source.fetch_flows())
        except Exception as error:
            flows = {"ok": False, "reason": str(error)}
            problems.append("FII/DII: {}".format(error))

    dates = [m["as_of"] for m in (nifty, bank) if m["ok"]]
    as_of = max(dates) if dates else None
    age = (today - datetime.strptime(as_of, "%Y-%m-%d").date()).days if as_of else 0

    if as_of == today.isoformat() and today.weekday() < 5 and now.time() < MARKET_CLOSE:
        notes.append("The market may still be open, so today's figures can change before the close.")
    if flows.get("ok") and as_of and flows["as_of"] != as_of:
        notes.append("FII/DII figures are for {}, while the price data is for {}.".format(flows["as_of"], as_of))

    direction = analysis.assess_direction(nifty, bank, vix, flows)
    risk = analysis.assess_risk(nifty, bank, vix, flows, age)

    technicals = {"vix": vix}
    for key, metrics in (("nifty", nifty), ("banknifty", bank)):
        if metrics["ok"]:
            signals = analysis.technical_signals(metrics)
            technicals[key] = {"ok": True, "name": metrics["name"], "signals": signals, "tally": analysis.tally(signals)}
        else:
            technicals[key] = {"ok": False, "name": metrics["name"], "reason": metrics["reason"]}

    opportunities = {
        "nifty": analysis.find_setups(nifty),
        "banknifty": analysis.find_setups(bank),
        "watchlist": quality_watchlist(session),
        "notes": [
            "Setups describe what the chart shows right now. They are not predictions and not advice.",
            "Levels use the index's average daily range (ATR): stop {}x, targets {}x and {}x, or the nearest "
            "pivot / 20-day high or low. They are reference points, not orders.".format(
                analysis.ATR_STOP, analysis.ATR_TARGET_1, analysis.ATR_TARGET_2),
            "The stock watchlist comes from fundamentals only. It says nothing about timing.",
        ],
    }

    if nifty["ok"]:
        headline_text = "Nifty 50 closed at {:,.0f} ({:+.2f}%). Trend: {}. Risk: {}.".format(
            nifty["close"], nifty["change_pct"] or 0.0, direction["label"].lower(), risk["level"].lower())
    else:
        headline_text = "Nifty 50 data is not available. See the notes below."

    return {
        "generated_at": now.isoformat(),
        "as_of": as_of,
        "headline": {"text": headline_text, "direction": direction["label"], "direction_tone": direction["tone"],
                     "risk": risk["level"], "risk_tone": risk["tone"]},
        "direction": direction, "nifty": nifty, "banknifty": bank,
        "technicals": technicals, "flows": flows,
        "opportunities": opportunities, "risk": risk,
        "problems": problems, "notes": notes, "disclaimer": DISCLAIMER,
    }


# ---------- text version ----------

def _n(value, digits=2):
    return "n/a" if value is None else "{:,.{d}f}".format(value, d=digits)


def _p(value, digits=2):
    return "n/a" if value is None else "{:+.{d}f}%".format(value, d=digits)


def _mark(result):
    return "n/a" if result is None else ("yes" if result else "no ")


def _index_lines(m):
    if not m["ok"]:
        return ["   Not available: " + m["reason"]]
    returns, sma, piv = m["returns"], m["sma"], m["pivots"]
    return [
        "   Close {} ({} points, {})   as of {}".format(_n(m["close"]), _n(m["change"]), _p(m["change_pct"]), m["as_of"]),
        "   Day range {} to {}".format(_n(m["day_low"]), _n(m["day_high"])),
        "   Change: 5 days {}, 20 days {}, 60 days {}".format(_p(returns["5d"]), _p(returns["20d"]), _p(returns["60d"])),
        "   52-week range {} to {}  (now {} from the high, {} above the low)".format(
            _n(m["low_52w"], 0), _n(m["high_52w"], 0), _p(m["from_high_pct"], 1), _p(m["from_low_pct"], 1)),
        "   Averages: 20-day {}, 50-day {}, 200-day {}".format(_n(sma["20"], 0), _n(sma["50"], 0), _n(sma["200"], 0)),
        "   Next-session reference levels: S2 {}  S1 {}  Pivot {}  R1 {}  R2 {}".format(
            _n(piv["S2"], 0), _n(piv["S1"], 0), _n(piv["P"], 0), _n(piv["R1"], 0), _n(piv["R2"], 0)),
        "   20-day high {} / low {}".format(_n(m["prior_high_20"], 0), _n(m["prior_low_20"], 0)),
    ]


def render_text(report):
    out = []
    add = out.append
    when = datetime.fromisoformat(report["generated_at"])
    add("DAILY MARKET REPORT   (price data as of {})".format(report["as_of"] or "n/a"))
    add("Generated {}".format(when.strftime("%d %b %Y, %I:%M %p")))
    add("")
    add(report["headline"]["text"])
    for line in report["notes"]:
        add("Note: " + line)
    add("")

    d = report["direction"]
    add("1. MARKET DIRECTION: {}".format(d["label"]))
    add("   " + d["text"])
    add("   {:<48}{:<10}{}".format("Rule", "Nifty", "Bank Nifty"))
    for rule in d["rules"]:
        add("   {:<48}{:<10}{}".format(rule["text"], _mark(rule["nifty"]), _mark(rule["banknifty"])))
    for item in d["confirmations"]:
        add("   - " + item["text"])
    add("")

    add("2. NIFTY 50")
    out.extend(_index_lines(report["nifty"]))
    add("")
    add("3. BANK NIFTY")
    out.extend(_index_lines(report["banknifty"]))
    nifty, bank = report["nifty"], report["banknifty"]
    if nifty["ok"] and bank["ok"]:
        gap = (bank["returns"]["20d"] or 0) - (nifty["returns"]["20d"] or 0)
        add("   Versus Nifty over 20 days: {:+.1f} points ({})".format(gap, "leading" if gap > 1 else "lagging" if gap < -1 else "in step"))
    add("")

    add("4. TECHNICAL INDICATORS")
    for key, title in (("nifty", "Nifty 50"), ("banknifty", "Bank Nifty")):
        block = report["technicals"][key]
        add("   " + title)
        if not block["ok"]:
            add("     Not available: " + block["reason"])
            continue
        for line in block["signals"]:
            add("     {:<24}{:<10}{}".format(line["indicator"], line["value"], line["reading"]))
    vix = report["technicals"]["vix"]
    if vix["ok"]:
        add("   India VIX {:.1f} ({}, {} over 5 days). {}".format(vix["level"], vix["label"].lower(), _p(vix["change_5d_pct"], 1), vix["reading"]))
    else:
        add("   India VIX: not available")
    add("")

    flows = report["flows"]
    add("5. FII / DII ACTIVITY (rupees crore)")
    if flows["ok"]:
        add("   {:<12}{:>12}{:>12}{:>12}   {:>12}{:>12}{:>12}".format("Date", "FII buy", "FII sell", "FII net", "DII buy", "DII sell", "DII net"))
        for row in flows["recent"]:
            add("   {:<12}{:>12}{:>12}{:>12}   {:>12}{:>12}{:>12}".format(
                row["date"], _n(row["fii_buy"], 0), _n(row["fii_sell"], 0), _n(row["fii_net"], 0),
                _n(row["dii_buy"], 0), _n(row["dii_sell"], 0), _n(row["dii_net"], 0)))
        if flows["cumulative"]:
            c = flows["cumulative"]
            add("   Last {} days net: FII {}, DII {}".format(c["days"], _n(c["fii_net"], 0), _n(c["dii_net"], 0)))
        add("   " + flows["reading"])
    else:
        add("   Not available: " + flows["reason"])
    add("")

    add("6. TRADING OPPORTUNITIES (chart setups, not advice)")
    for key, title in (("nifty", "Nifty 50"), ("banknifty", "Bank Nifty")):
        for setup in report["opportunities"][key]:
            add("   {}: {} [{}]{}".format(title, setup["setup"], setup["bias"], "  (counter-trend)" if setup["counter_trend"] else ""))
            for reason in setup["why"]:
                add("     - " + reason)
            lv = setup["levels"]
            if lv:
                add("     Reference {} | stop {} | targets {} and {} | reward:risk {}".format(
                    _n(lv["reference"], 0), _n(lv["stop"], 0), _n(lv["target1"], 0), _n(lv["target2"], 0), _n(lv["reward_risk"])))
    if report["opportunities"]["watchlist"]:
        add("   Fundamentally strong stocks from your ranking (no timing signal):")
        for item in report["opportunities"]["watchlist"]:
            add("     - {} ({}) score {}".format(item["symbol"], item["name"], item["score"]))
    for line in report["opportunities"]["notes"]:
        add("   * " + line)
    add("")

    r = report["risk"]
    add("7. RISK ASSESSMENT: {} ({} of {} risk points)".format(r["level"], r["points"], r["max_points"]))
    for reason in r["reasons"]:
        add("   - " + reason["text"])
    for line in r["notes"]:
        add("   * " + line)
    add("")

    if report["problems"]:
        add("Problems while building this report:")
        for line in report["problems"]:
            add("   - " + line)
        add("")
    add(report["disclaimer"])
    return "\n".join(out)


def save_report(report, folder=None):
    """Write the day's report as JSON and text. Same day, same files: the latest run wins."""
    folder = folder or REPORT_DIR
    folder.mkdir(parents=True, exist_ok=True)
    stamp = datetime.fromisoformat(report["generated_at"]).strftime("%Y-%m-%d")
    json_path = folder / "market-{}.json".format(stamp)
    text_path = folder / "market-{}.txt".format(stamp)
    json_path.write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
    text_path.write_text(render_text(report) + "\n", encoding="utf-8")
    return json_path, text_path
