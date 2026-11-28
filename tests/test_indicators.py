"""Indicator maths, checked against numbers worked out by hand."""

import unittest

from analyzer.market import indicators as ta


class MovingAverageTests(unittest.TestCase):
    def test_sma(self):
        self.assertEqual(ta.sma([1, 2, 3, 4, 5], 3), [None, None, 2.0, 3.0, 4.0])

    def test_ema_starts_from_plain_average_then_weights_recent(self):
        # period 3 -> weight 0.5. Seed = (1+2+3)/3 = 2. Next: 4*.5 + 2*.5 = 3. Next: 5*.5 + 3*.5 = 4.
        self.assertEqual(ta.ema([1, 2, 3, 4, 5], 3), [None, None, 2.0, 3.0, 4.0])

    def test_not_enough_history_gives_all_none(self):
        self.assertEqual(ta.sma([1, 2], 5), [None, None])
        self.assertEqual(ta.ema([1, 2], 5), [None, None])

    def test_bad_period_is_rejected(self):
        with self.assertRaises(ValueError):
            ta.sma([1, 2, 3], 0)


class RsiTests(unittest.TestCase):
    def test_only_rising_prices_give_100(self):
        self.assertEqual(ta.rsi(list(range(1, 40)))[-1], 100.0)

    def test_only_falling_prices_give_0(self):
        self.assertEqual(ta.rsi(list(range(40, 1, -1)))[-1], 0.0)

    def test_flat_prices_give_50(self):
        self.assertEqual(ta.rsi([100.0] * 30)[-1], 50.0)

    def test_alternating_moves_stay_near_50(self):
        values = [100 + (i % 2) for i in range(60)]
        self.assertAlmostEqual(ta.rsi(values)[-1], 50.0, delta=3)

    def test_first_value_appears_after_one_period(self):
        series = ta.rsi(list(range(1, 30)), 14)
        self.assertIsNone(series[13])
        self.assertIsNotNone(series[14])


class MacdTests(unittest.TestCase):
    def test_constant_prices_give_zero_everywhere(self):
        line, signal, hist = ta.macd([50.0] * 60)
        self.assertAlmostEqual(line[-1], 0.0)
        self.assertAlmostEqual(signal[-1], 0.0)
        self.assertAlmostEqual(hist[-1], 0.0)

    def test_steadily_rising_prices_give_positive_line(self):
        line, signal, hist = ta.macd([100 + i for i in range(80)])
        self.assertGreater(line[-1], 0)
        self.assertEqual(len(line), 80)
        self.assertEqual(len(hist), 80)

    def test_warm_up_positions_are_none(self):
        line, signal, hist = ta.macd([100 + i for i in range(80)])
        self.assertIsNone(line[24])      # slow average needs 26 values
        self.assertIsNotNone(line[25])
        self.assertIsNone(signal[32])    # then 9 more for the signal line
        self.assertIsNotNone(signal[33])


class BollingerTests(unittest.TestCase):
    def test_constant_prices_have_zero_width(self):
        middle, upper, lower = ta.bollinger([10.0] * 25)
        self.assertEqual(upper[-1], middle[-1])
        self.assertEqual(lower[-1], middle[-1])

    def test_bands_are_two_standard_deviations_out(self):
        values = [1.0, 2.0, 3.0, 4.0, 5.0]  # mean 3, population standard deviation sqrt(2)
        middle, upper, lower = ta.bollinger(values, period=5, width=2.0)
        self.assertAlmostEqual(middle[-1], 3.0)
        self.assertAlmostEqual(upper[-1], 3.0 + 2 * 2 ** 0.5)
        self.assertAlmostEqual(lower[-1], 3.0 - 2 * 2 ** 0.5)


class AtrTests(unittest.TestCase):
    def test_constant_daily_range(self):
        closes = [100.0] * 30
        out = ta.atr([101.0] * 30, [99.0] * 30, closes, period=14)  # each day's range is 2
        self.assertAlmostEqual(out[-1], 2.0)
        self.assertIsNone(out[13])

    def test_a_gap_counts_as_part_of_the_range(self):
        highs = [101, 101, 111]
        lows = [99, 99, 109]
        closes = [100, 100, 110]  # day 3 opens far above the previous close of 100
        out = ta.atr(highs, lows, closes, period=2)
        # true ranges: day2 = 2, day3 = max(2, |111-100|, |109-100|) = 11 -> first ATR is their average
        self.assertAlmostEqual(out[2], (2 + 11) / 2)


class PivotTests(unittest.TestCase):
    def test_levels(self):
        levels = ta.pivot_levels(110, 90, 100)
        self.assertEqual(levels, {"P": 100.0, "R1": 110.0, "R2": 120.0, "S1": 90.0, "S2": 80.0})


class PctChangeTests(unittest.TestCase):
    def test_values(self):
        self.assertAlmostEqual(ta.pct_change(110, 100), 10.0)
        self.assertAlmostEqual(ta.pct_change(90, 100), -10.0)
        self.assertIsNone(ta.pct_change(5, 0))
        self.assertIsNone(ta.pct_change(None, 5))


if __name__ == "__main__":
    unittest.main()
