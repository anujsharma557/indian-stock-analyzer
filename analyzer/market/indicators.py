"""Technical indicators as plain functions on lists of numbers.

Every function that returns a series returns a list the same length as its input.
Positions where there is not enough history yet hold None.
"""

from statistics import pstdev


def sma(values, period):
    """Simple moving average: the plain average of the last `period` values."""
    if period <= 0:
        raise ValueError("period must be positive")
    out = [None] * len(values)
    running = 0.0
    for index, value in enumerate(values):
        running += value
        if index >= period:
            running -= values[index - period]
        if index >= period - 1:
            out[index] = running / period
    return out


def ema(values, period):
    """Exponential moving average: recent values count more. Starts from the first plain average."""
    if period <= 0:
        raise ValueError("period must be positive")
    out = [None] * len(values)
    if len(values) < period:
        return out
    weight = 2.0 / (period + 1)
    previous = sum(values[:period]) / period
    out[period - 1] = previous
    for index in range(period, len(values)):
        previous = values[index] * weight + previous * (1 - weight)
        out[index] = previous
    return out


def _rsi_from_averages(average_gain, average_loss):
    if average_loss == 0:
        return 100.0 if average_gain > 0 else 50.0  # a completely flat series is neutral
    return 100.0 - 100.0 / (1.0 + average_gain / average_loss)


def rsi(values, period=14):
    """Relative Strength Index (Wilder). 0 to 100: above 70 is often called overbought, below 30 oversold."""
    out = [None] * len(values)
    if len(values) <= period:
        return out
    gains = losses = 0.0
    for index in range(1, period + 1):
        change = values[index] - values[index - 1]
        gains += max(change, 0.0)
        losses += max(-change, 0.0)
    average_gain, average_loss = gains / period, losses / period
    out[period] = _rsi_from_averages(average_gain, average_loss)
    for index in range(period + 1, len(values)):
        change = values[index] - values[index - 1]
        average_gain = (average_gain * (period - 1) + max(change, 0.0)) / period
        average_loss = (average_loss * (period - 1) + max(-change, 0.0)) / period
        out[index] = _rsi_from_averages(average_gain, average_loss)
    return out


def macd(values, fast=12, slow=26, signal=9):
    """MACD. Returns (line, signal_line, histogram). Histogram above zero means momentum is up."""
    fast_ema, slow_ema = ema(values, fast), ema(values, slow)
    line = [
        (f - s) if f is not None and s is not None else None
        for f, s in zip(fast_ema, slow_ema)
    ]
    signal_line = [None] * len(values)
    start = next((i for i, value in enumerate(line) if value is not None), None)
    if start is not None:
        for offset, value in enumerate(ema(line[start:], signal)):
            signal_line[start + offset] = value
    histogram = [
        (m - s) if m is not None and s is not None else None
        for m, s in zip(line, signal_line)
    ]
    return line, signal_line, histogram


def bollinger(values, period=20, width=2.0):
    """Bollinger Bands. Returns (middle, upper, lower): the average and a band `width` standard deviations each side."""
    middle = sma(values, period)
    upper = [None] * len(values)
    lower = [None] * len(values)
    for index in range(period - 1, len(values)):
        spread = pstdev(values[index - period + 1 : index + 1])
        upper[index] = middle[index] + width * spread
        lower[index] = middle[index] - width * spread
    return middle, upper, lower


def atr(highs, lows, closes, period=14):
    """Average True Range (Wilder): the typical size of a day's move, in the same units as price."""
    count = len(closes)
    out = [None] * count
    if count <= period:
        return out
    true_ranges = [None] + [
        max(
            highs[i] - lows[i],
            abs(highs[i] - closes[i - 1]),
            abs(lows[i] - closes[i - 1]),
        )
        for i in range(1, count)
    ]
    previous = sum(true_ranges[1 : period + 1]) / period
    out[period] = previous
    for index in range(period + 1, count):
        previous = (previous * (period - 1) + true_ranges[index]) / period
        out[index] = previous
    return out


def pivot_levels(high, low, close):
    """Classic pivot points from one day's high, low and close. They are watched as next-day support and resistance."""
    pivot = (high + low + close) / 3.0
    return {
        "P": pivot,
        "R1": 2 * pivot - low,
        "R2": pivot + (high - low),
        "S1": 2 * pivot - high,
        "S2": pivot - (high - low),
    }


def pct_change(new, old):
    """Percent change from old to new, or None if it cannot be worked out."""
    if new is None or old is None or old == 0:
        return None
    return (new - old) / old * 100.0
