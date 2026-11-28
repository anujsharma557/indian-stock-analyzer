"""Turns index prices and FII/DII numbers into plain-English findings.

Pure rules on numbers: no network and no AI, so the same inputs always give the same
report and every line can be checked by hand. The thresholds below are common
rules of thumb, not laws. Change them and the whole report follows.

Tones used everywhere: "good", "bad", "warn", "neutral".
"""

from . import indicators as ta

MIN_ROWS = 30          # days of history needed before an index is analysed
CHART_DAYS = 120       # days drawn on the chart

VIX_LOW, VIX_ELEVATED, VIX_HIGH = 13.0, 18.0, 25.0   # India VIX levels
RSI_OVERBOUGHT, RSI_OVERSOLD = 70.0, 30.0
ATR_PCT_NORMAL, ATR_PCT_HIGH = 1.1, 1.6              # a day's typical range as % of price
STRETCH_PCT = 10.0                                   # % away from the 200-day average
BIG_MOVE_PCT = 2.0                                   # a one-day move this big is unusual
SIGNIFICANT_FLOW_CR = 2000.0                         # FII/DII net flow, rupees crore
HEAVY_FLOW_CR = 5000.0
STALE_DAYS = 4                                       # older than this: warn that data is old

ATR_STOP, ATR_TARGET_1, ATR_TARGET_2 = 1.5, 1.5, 3.0  # setup levels, in multiples of ATR

TREND_RULES = (
    ("above_sma20", "Close is above the 20-day average"),
    ("above_sma50", "Close is above the 50-day average"),
    ("above_sma200", "Close is above the 200-day average"),
    ("sma20_over_sma50", "20-day average is above the 50-day average"),
    ("sma50_over_sma200", "50-day average is above the 200-day average"),
    ("macd_positive", "MACD is above its signal line"),
    ("rsi_above_50", "RSI is above 50"),
    ("rising_20d", "Index is up over the last 20 sessions"),
)


# ---------- small helpers ----------

def _gt(a, b):
    return None if a is None or b is None else a > b


def _at(series, index):
    return series[index] if 0 <= index < len(series) else None


def _clean(rows, need_range=True):
    """Drop unusable rows and repeated dates, oldest first."""
    keep = {}
    for row in rows:
        if row.get("close") is None:
            continue
        if need_range and (row.get("high") is None or row.get("low") is None):
            continue
        keep[row["trade_date"]] = row
    return [keep[day] for day in sorted(keep)]


def label_for_ratio(ratio):
    if ratio is None:
        return "Unavailable"
    if ratio >= 0.6:
        return "Bullish"
    if ratio >= 0.25:
        return "Mildly bullish"
    if ratio > -0.25:
        return "Neutral"
    if ratio > -0.6:
        return "Mildly bearish"
    return "Bearish"


def tone_for_label(label):
    if label in ("Bullish", "Mildly bullish"):
        return "good"
    if label in ("Bearish", "Mildly bearish"):
        return "bad"
    return "neutral"


def money(value):
    return "₹{:,.0f} Cr".format(abs(value))


# ---------- one index ----------

def analyze_index(name, symbol, rows):
    """Everything the report needs to know about one index, from its daily prices."""
    rows = _clean(rows)
    if len(rows) < MIN_ROWS:
        return {
            "name": name, "symbol": symbol, "ok": False,
            "reason": "Only {} days of price history came back (at least {} are needed).".format(len(rows), MIN_ROWS),
        }
    dates = [row["trade_date"] for row in rows]
    closes = [row["close"] for row in rows]
    highs = [row["high"] for row in rows]
    lows = [row["low"] for row in rows]
    last = len(rows) - 1

    sma20, sma50, sma200 = ta.sma(closes, 20), ta.sma(closes, 50), ta.sma(closes, 200)
    rsi_series = ta.rsi(closes, 14)
    macd_line, macd_signal, macd_hist = ta.macd(closes)
    bb_mid, bb_up, bb_low = ta.bollinger(closes, 20, 2.0)
    atr_series = ta.atr(highs, lows, closes, 14)

    close, previous = closes[last], closes[last - 1]
    window = slice(max(0, len(rows) - 252), None)
    hist_now, hist_before = macd_hist[last], _at(macd_hist, last - 1)
    recent_hist = [value for value in macd_hist[-4:] if value is not None]
    crossed = any(a * b < 0 for a, b in zip(recent_hist, recent_hist[1:]))
    band_width = (bb_up[last] - bb_low[last]) if bb_up[last] is not None else None
    percent_b = (close - bb_low[last]) / band_width if band_width else None
    atr_now = atr_series[last]
    high_52w, low_52w = max(highs[window]), min(lows[window])

    metrics = {
        "name": name, "symbol": symbol, "ok": True,
        "as_of": dates[last].isoformat(),
        "history_days": len(rows),
        "close": close, "prev_close": previous,
        "change": close - previous, "change_pct": ta.pct_change(close, previous),
        "day_high": highs[last], "day_low": lows[last],
        "returns": {
            "5d": ta.pct_change(close, _at(closes, last - 5)),
            "20d": ta.pct_change(close, _at(closes, last - 20)),
            "60d": ta.pct_change(close, _at(closes, last - 60)),
        },
        "high_52w": high_52w, "low_52w": low_52w,
        "from_high_pct": ta.pct_change(close, high_52w),
        "from_low_pct": ta.pct_change(close, low_52w),
        "sma": {"20": sma20[last], "50": sma50[last], "200": sma200[last]},
        "rsi": rsi_series[last],
        "macd": {
            "line": macd_line[last], "signal": macd_signal[last], "hist": hist_now,
            "state": None if hist_now is None else ("above signal" if hist_now > 0 else "below signal"),
            "crossed_recently": crossed,
        },
        "bollinger": {"upper": bb_up[last], "mid": bb_mid[last], "lower": bb_low[last],
                      "percent_b": percent_b,
                      "bandwidth": (band_width / bb_mid[last] * 100) if band_width and bb_mid[last] else None},
        "atr": atr_now,
        "atr_pct": (atr_now / close * 100) if atr_now is not None else None,
        "pivots": ta.pivot_levels(highs[last], lows[last], close),
        "prior_high_20": max(highs[-21:-1]),
        "prior_low_20": min(lows[-21:-1]),
        "chart": {
            "dates": [d.isoformat() for d in dates[-CHART_DAYS:]],
            "close": [round(v, 2) for v in closes[-CHART_DAYS:]],
            "sma20": [None if v is None else round(v, 2) for v in sma20[-CHART_DAYS:]],
            "sma50": [None if v is None else round(v, 2) for v in sma50[-CHART_DAYS:]],
        },
    }
    metrics["trend"] = assess_trend(metrics)
    return metrics


def assess_trend(metrics):
    """Score the trend with eight yes/no rules. Each yes is +1, each no is -1, missing data is skipped."""
    sma, close = metrics["sma"], metrics["close"]
    results = {
        "above_sma20": _gt(close, sma["20"]),
        "above_sma50": _gt(close, sma["50"]),
        "above_sma200": _gt(close, sma["200"]),
        "sma20_over_sma50": _gt(sma["20"], sma["50"]),
        "sma50_over_sma200": _gt(sma["50"], sma["200"]),
        "macd_positive": _gt(metrics["macd"]["hist"], 0),
        "rsi_above_50": _gt(metrics["rsi"], 50),
        "rising_20d": _gt(metrics["returns"]["20d"], 0),
    }
    score = sum(1 if value else -1 for value in results.values() if value is not None)
    applicable = sum(1 for value in results.values() if value is not None)
    ratio = score / applicable if applicable else None
    label = label_for_ratio(ratio)
    return {
        "score": score, "applicable": applicable, "ratio": ratio,
        "label": label, "tone": tone_for_label(label),
        "rules": [{"id": key, "text": text, "result": results[key]} for key, text in TREND_RULES],
    }


def technical_signals(metrics):
    """A readable line per indicator: value, what it suggests, and its tone."""
    close = metrics["close"]
    lines = []

    rsi = metrics["rsi"]
    if rsi is not None:
        if rsi >= RSI_OVERBOUGHT:
            reading, tone = "Overbought: a pullback is more likely", "warn"
        elif rsi <= RSI_OVERSOLD:
            reading, tone = "Oversold: a bounce is more likely", "warn"
        elif rsi > 50:
            reading, tone = "Above 50: buyers have the edge", "good"
        else:
            reading, tone = "Below 50: sellers have the edge", "bad"
        lines.append({"indicator": "RSI (14)", "value": "{:.1f}".format(rsi), "reading": reading, "tone": tone})

    macd = metrics["macd"]
    if macd["hist"] is not None:
        reading = "MACD is {}".format(macd["state"])
        if macd["crossed_recently"]:
            reading += ", and it crossed in the last 3 sessions"
        lines.append({"indicator": "MACD (12, 26, 9)", "value": "{:+.1f}".format(macd["hist"]),
                      "reading": reading, "tone": "good" if macd["hist"] > 0 else "bad"})

    for period in ("20", "50", "200"):
        average = metrics["sma"][period]
        if average is None:
            lines.append({"indicator": "{}-day average".format(period), "value": "n/a",
                          "reading": "Not enough history yet", "tone": "neutral"})
            continue
        gap = ta.pct_change(close, average)
        above = close > average
        lines.append({"indicator": "{}-day average".format(period), "value": "{:,.0f}".format(average),
                      "reading": "Price is {:.1f}% {}".format(abs(gap), "above" if above else "below"),
                      "tone": "good" if above else "bad"})

    percent_b = metrics["bollinger"]["percent_b"]
    if percent_b is not None:
        if percent_b > 1:
            reading, tone = "Above the upper band: stretched", "warn"
        elif percent_b < 0:
            reading, tone = "Below the lower band: stretched", "warn"
        elif percent_b >= 0.5:
            reading, tone = "In the upper half of the bands", "good"
        else:
            reading, tone = "In the lower half of the bands", "bad"
        lines.append({"indicator": "Bollinger (20, 2)", "value": "{:.2f}".format(percent_b), "reading": reading, "tone": tone})

    atr_pct = metrics["atr_pct"]
    if atr_pct is not None:
        if atr_pct >= ATR_PCT_HIGH:
            reading, tone = "High: big daily swings", "warn"
        elif atr_pct >= ATR_PCT_NORMAL:
            reading, tone = "Normal daily swings", "neutral"
        else:
            reading, tone = "Low: quiet trading", "neutral"
        lines.append({"indicator": "ATR (14), % of price", "value": "{:.2f}%".format(atr_pct), "reading": reading, "tone": tone})
    return lines


def tally(lines):
    counts = {"good": 0, "bad": 0, "warn": 0, "neutral": 0}
    for line in lines:
        counts[line["tone"]] += 1
    return counts


# ---------- India VIX ----------

def analyze_vix(rows):
    rows = _clean(rows, need_range=False)
    if not rows:
        return {"ok": False, "reason": "No India VIX data came back."}
    level = rows[-1]["close"]
    change = ta.pct_change(level, rows[-6]["close"]) if len(rows) > 5 else None
    if level < VIX_LOW:
        label, reading, tone = "Low", "Markets are calm. Sudden spikes are still possible.", "good"
    elif level < VIX_ELEVATED:
        label, reading, tone = "Moderate", "A normal range of expected swings.", "neutral"
    elif level < VIX_HIGH:
        label, reading, tone = "Elevated", "Traders expect bigger swings than usual.", "warn"
    else:
        label, reading, tone = "High", "Fear is high. Large swings are likely.", "bad"
    return {"ok": True, "as_of": rows[-1]["trade_date"].isoformat(), "level": level,
            "change_5d_pct": change, "label": label, "reading": reading, "tone": tone}


# ---------- FII / DII ----------

def _read_flows(fii, dii):
    if fii is None or dii is None:
        return "Only part of the FII/DII data is available.", "neutral"
    fii_text = "FIIs net {} {}".format("bought" if fii >= 0 else "sold", money(fii))
    dii_text = "DIIs net {} {}".format("bought" if dii >= 0 else "sold", money(dii))
    if fii < 0 and dii >= 0:
        tone = "warn" if abs(fii) >= SIGNIFICANT_FLOW_CR else "neutral"
        return "{}; {}. Domestic buying cushioned the foreign selling.".format(fii_text, dii_text), tone
    if fii >= 0 and dii >= 0:
        return "{}; {}. Both are buying, which supports prices.".format(fii_text, dii_text), "good"
    if fii < 0 and dii < 0:
        return "{}; {}. Both are selling, which adds pressure.".format(fii_text, dii_text), "bad"
    return "{}; {}. Foreign money is coming in while domestic funds take profits.".format(fii_text, dii_text), "good"


def analyze_flows(flows):
    rows = sorted((f for f in flows if f.get("date")), key=lambda f: f["date"])
    if not rows:
        return {"ok": False, "reason": "No FII/DII rows were available."}
    latest = rows[-1]
    recent = rows[-5:]
    cumulative = None
    if len(recent) >= 2:
        cumulative = {
            "days": len(recent),
            "fii_net": sum(r["fii_net"] for r in recent if r.get("fii_net") is not None),
            "dii_net": sum(r["dii_net"] for r in recent if r.get("dii_net") is not None),
        }
    reading, tone = _read_flows(latest.get("fii_net"), latest.get("dii_net"))

    def as_text(row):
        return dict(row, date=row["date"].isoformat())

    return {"ok": True, "as_of": latest["date"].isoformat(), "unit": "₹ crore",
            "latest": as_text(latest), "recent": [as_text(r) for r in recent],
            "cumulative": cumulative, "reading": reading, "tone": tone}


# ---------- trading setups ----------

def _levels(metrics, side):
    """Reference level, stop and two targets from ATR and the nearest support/resistance."""
    atr, close, pivots = metrics["atr"], metrics["close"], metrics["pivots"]
    if atr is None:
        return None
    if side == "long":
        stop = close - ATR_STOP * atr
        above = sorted(v for v in (pivots["R1"], metrics["prior_high_20"]) if v is not None and v > close)
        target1 = above[0] if above else close + ATR_TARGET_1 * atr
        target2 = pivots["R2"] if pivots["R2"] > target1 else close + ATR_TARGET_2 * atr
        if target2 <= target1:
            target2 = target1 + atr
        risk, reward = close - stop, target1 - close
    else:
        stop = close + ATR_STOP * atr
        below = sorted((v for v in (pivots["S1"], metrics["prior_low_20"]) if v is not None and v < close), reverse=True)
        target1 = below[0] if below else close - ATR_TARGET_1 * atr
        target2 = pivots["S2"] if pivots["S2"] < target1 else close - ATR_TARGET_2 * atr
        if target2 >= target1:
            target2 = target1 - atr
        risk, reward = stop - close, close - target1
    return {"side": side, "reference": close, "stop": stop, "target1": target1, "target2": target2,
            "reward_risk": round(reward / risk, 2) if risk > 0 else None}


def find_setups(metrics):
    """Rule-based chart setups for one index. These describe what the chart shows; they are not advice."""
    if not metrics.get("ok"):
        return []
    close = metrics["close"]
    sma = metrics["sma"]
    rsi, hist = metrics["rsi"], metrics["macd"]["hist"]
    percent_b = metrics["bollinger"]["percent_b"]
    sma20, sma50, sma200 = sma["20"], sma["50"], sma["200"]
    setups = []

    def add(title, bias, why, side=None, counter_trend=False):
        setups.append({"setup": title, "bias": bias, "why": why,
                       "levels": _levels(metrics, side) if side else None,
                       "counter_trend": counter_trend})

    uptrend = sma20 is not None and sma50 is not None and close > sma20 > sma50 and (hist or 0) > 0
    downtrend = sma20 is not None and sma50 is not None and close < sma20 < sma50 and (hist or 0) < 0

    if rsi is not None and rsi >= RSI_OVERBOUGHT and (percent_b or 0) > 1:
        add("Overbought: avoid chasing", "neutral",
            ["RSI is {:.0f} and price is above the upper Bollinger band.".format(rsi),
             "Stretched moves often pause or pull back, so fresh buying here has less margin for error."])
    elif uptrend and rsi is not None and 50 <= rsi < RSI_OVERBOUGHT:
        add("Uptrend continuation", "bullish",
            ["Close is above the 20-day and 50-day averages, and the 20-day is above the 50-day.",
             "MACD is positive and RSI is {:.0f}, so momentum is up without being stretched.".format(rsi)], "long")
    if close > metrics["prior_high_20"] and sma50 is not None and close > sma50 and not any(s["bias"] == "neutral" for s in setups):
        add("Breakout above the 20-day high", "bullish",
            ["Close is above the highest high of the previous 20 sessions ({:,.0f}).".format(metrics["prior_high_20"]),
             "Breakouts that fail quickly are common, so the stop level matters."], "long")
    if sma50 is not None and close > sma50 and rsi is not None and 35 <= rsi < 50 and sma20 is not None and close < sma20:
        add("Pullback inside an uptrend", "bullish",
            ["Price is above the 50-day average but below the 20-day, and RSI has cooled to {:.0f}.".format(rsi),
             "This is the dip-in-a-rising-market pattern. It fails if the 50-day average breaks."], "long")
    if (rsi is not None and rsi <= RSI_OVERSOLD) or (percent_b is not None and percent_b < 0):
        add("Oversold bounce (against the trend)", "bullish",
            ["RSI is {:.0f} or price is below the lower Bollinger band.".format(rsi if rsi is not None else 0),
             "Counter-trend bounces are higher risk: the larger trend may still be down."], "long", counter_trend=True)
    if downtrend and rsi is not None and RSI_OVERSOLD < rsi <= 50:
        add("Downtrend continuation", "bearish",
            ["Close is below the 20-day and 50-day averages, and the 20-day is below the 50-day.",
             "MACD is negative and RSI is {:.0f}.".format(rsi)], "short")
    if close < metrics["prior_low_20"] and sma50 is not None and close < sma50:
        add("Breakdown below the 20-day low", "bearish",
            ["Close is below the lowest low of the previous 20 sessions ({:,.0f}).".format(metrics["prior_low_20"]),
             "Breakdowns can reverse quickly, so the stop level matters."], "short")

    if not setups:
        add("No clear setup", "neutral",
            ["Signals are mixed, so the chart does not show an edge right now.",
             "Staying out is a valid position."])
    return setups[:3]


# ---------- direction and risk ----------

def assess_direction(nifty, banknifty, vix, flows):
    indexes = [m for m in (nifty, banknifty) if m.get("ok")]
    ratios = [m["trend"]["ratio"] for m in indexes if m["trend"]["ratio"] is not None]
    ratio = sum(ratios) / len(ratios) if ratios else None
    label = label_for_ratio(ratio)

    rules = []
    for rule_id, text in TREND_RULES:
        entry = {"id": rule_id, "text": text}
        for key, metrics in (("nifty", nifty), ("banknifty", banknifty)):
            found = None
            if metrics.get("ok"):
                found = next(r["result"] for r in metrics["trend"]["rules"] if r["id"] == rule_id)
            entry[key] = found
        rules.append(entry)

    confirmations = []
    if flows.get("ok"):
        confirmations.append({"text": "FII/DII flows: " + flows["reading"], "tone": flows["tone"]})
    if vix.get("ok"):
        confirmations.append({"text": "India VIX is {:.1f} ({}). {}".format(vix["level"], vix["label"].lower(), vix["reading"]), "tone": vix["tone"]})
    if nifty.get("ok") and banknifty.get("ok"):
        gap = (banknifty["returns"]["20d"] or 0) - (nifty["returns"]["20d"] or 0)
        if gap > 1:
            confirmations.append({"text": "Bank Nifty is leading Nifty over 20 sessions ({:+.1f} points).".format(gap), "tone": "good"})
        elif gap < -1:
            confirmations.append({"text": "Bank Nifty is lagging Nifty over 20 sessions ({:+.1f} points).".format(gap), "tone": "warn"})
        else:
            confirmations.append({"text": "Bank Nifty is moving in step with Nifty.", "tone": "neutral"})

    parts = []
    for m in indexes:
        parts.append("{}: {} ({} of {} rules positive)".format(
            m["name"], m["trend"]["label"].lower(),
            sum(1 for r in m["trend"]["rules"] if r["result"] is True), m["trend"]["applicable"]))
    text = "; ".join(parts) + "." if parts else "Index prices were not available."
    return {"label": label, "tone": tone_for_label(label), "ratio": ratio,
            "nifty": _brief(nifty), "banknifty": _brief(banknifty),
            "rules": rules, "confirmations": confirmations, "text": text}


def _brief(metrics):
    if not metrics.get("ok"):
        return {"ok": False}
    trend = metrics["trend"]
    return {"ok": True, "label": trend["label"], "tone": trend["tone"], "score": trend["score"], "applicable": trend["applicable"]}


def assess_risk(nifty, banknifty, vix, flows, data_age_days=0):
    """Add up risk points from volatility, stretch, extremes, flows and disagreement."""
    points, reasons = 0, []

    def flag(add, text, tone="warn"):
        nonlocal points
        points += add
        reasons.append({"text": text, "tone": tone, "points": add})

    if vix.get("ok"):
        level = vix["level"]
        if level >= VIX_HIGH:
            flag(3, "India VIX is {:.1f}, a high level. Large swings are likely.".format(level), "bad")
        elif level >= VIX_ELEVATED:
            flag(2, "India VIX is {:.1f}, elevated. Expect bigger swings than usual.".format(level))
        elif level >= VIX_LOW:
            flag(1, "India VIX is {:.1f}, in the normal range.".format(level), "neutral")
        else:
            flag(0, "India VIX is {:.1f}, low. Calm markets can turn quickly.".format(level), "neutral")

    for metrics in (nifty, banknifty):
        if not metrics.get("ok"):
            continue
        name = metrics["name"]
        atr_pct = metrics["atr_pct"]
        if atr_pct is not None and atr_pct >= ATR_PCT_HIGH:
            flag(2, "{} is moving about {:.1f}% a day, a high level of volatility.".format(name, atr_pct), "bad")
        elif atr_pct is not None and atr_pct >= ATR_PCT_NORMAL:
            flag(1, "{} is moving about {:.1f}% a day.".format(name, atr_pct), "neutral")
        sma200 = metrics["sma"]["200"]
        if sma200:
            gap = ta.pct_change(metrics["close"], sma200)
            if gap >= STRETCH_PCT:
                flag(1, "{} is {:.0f}% above its 200-day average: stretched, so pullbacks can be sharp.".format(name, gap))
            elif gap <= -STRETCH_PCT:
                flag(1, "{} is {:.0f}% below its 200-day average: a stressed market.".format(name, abs(gap)))
        if metrics["rsi"] is not None and (metrics["rsi"] >= RSI_OVERBOUGHT or metrics["rsi"] <= RSI_OVERSOLD):
            flag(1, "{} RSI is {:.0f}, an extreme reading.".format(name, metrics["rsi"]))
        if metrics["change_pct"] is not None and abs(metrics["change_pct"]) >= BIG_MOVE_PCT:
            flag(1, "{} moved {:+.1f}% in one day, an unusually big move.".format(name, metrics["change_pct"]))

    if flows.get("ok") and flows["latest"].get("fii_net") is not None:
        fii = flows["latest"]["fii_net"]
        if fii <= -HEAVY_FLOW_CR:
            flag(2, "FIIs net sold {}, heavy foreign selling.".format(money(fii)), "bad")
        elif fii <= -SIGNIFICANT_FLOW_CR:
            flag(1, "FIIs net sold {}, significant foreign selling.".format(money(fii)))

    if nifty.get("ok") and banknifty.get("ok"):
        a, b = nifty["trend"]["tone"], banknifty["trend"]["tone"]
        if {a, b} == {"good", "bad"}:
            flag(1, "Nifty and Bank Nifty disagree on direction, a sign of a divided market.")

    if data_age_days > STALE_DAYS:
        reasons.append({"text": "The latest price data is {} days old. Check why before using this report.".format(data_age_days),
                        "tone": "warn", "points": 0})

    level = "High" if points >= 6 else "Elevated" if points >= 4 else "Moderate" if points >= 2 else "Low"
    tone = {"High": "bad", "Elevated": "warn", "Moderate": "neutral", "Low": "good"}[level]
    return {"level": level, "tone": tone, "points": points, "max_points": 14, "reasons": reasons,
            "notes": ["This report cannot see scheduled events such as RBI policy, the US Fed, budgets, company results or expiry days. Check the calendar yourself.",
                      "Stops and position size are your decisions. A smaller position and a defined exit limit the damage when a setup fails."]}
