"""trader-study: charges, the trade simulator and the walk-forward pieces. Offline."""

import unittest

from _load import load

st = load("trader-study", "study", "IN")
FREE = st.CostModel(flat_pct=0.0)


def path(bars):
    return st.make_path(bars, 0, len(bars) - 1)


class Charges(unittest.TestCase):
    def test_groww_round_trip_matches_a_hand_calculation(self):
        # 200 x Rs 2450 = Rs 4.9 lakh: brokerage 20 + 20 (capped), STT 122.50, exchange 30.09,
        # SEBI 0.98, stamp 14.70, GST 18 % of (40 + 30.09 + 0.98) = 12.79. Total 221.06.
        self.assertAlmostEqual(st.intraday_charges(2450, 200, "groww"), 221.06, places=1)

    def test_brokerage_cap_and_minimum(self):
        g = st.BROKERS["groww"]
        self.assertEqual(st.order_brokerage(g, 1000000), 20)
        self.assertEqual(st.order_brokerage(g, 1000), 5)
        self.assertAlmostEqual(st.order_brokerage(g, 10000), 10)

    def test_small_trades_pay_more_in_percent(self):
        small = st.intraday_charges(10000, 1, "groww") / 10000
        big = st.intraday_charges(200000, 1, "groww") / 200000
        self.assertGreater(small, 2 * big)

    def test_cost_in_r_and_untradable_size(self):
        c = st.CostModel("groww", 500, 2)
        self.assertIsNone(c.r(5000, 600))              # one share risks more than Rs 500
        r1, r2 = c.r(1000, 10), c.r(1000, 5)
        self.assertGreater(r2, r1)                     # a tighter stop pays more in R
        self.assertAlmostEqual(st.CostModel(flat_pct=0.1).r(1000, 10), 0.1)

    def test_unknown_broker_is_refused(self):
        with self.assertRaises(st.StudyError):
            st.CostModel("nobroker")


class Simulate(unittest.TestCase):
    # bars are [open, high, low, close, volume]; entry 100, stop 99 (1R = 1), target 102
    def test_target(self):
        r = st.simulate(100, 99, 102, path([[100, 101, 99.5, 100.5, 0], [100.5, 102.5, 100, 102, 0]]), FREE)
        self.assertAlmostEqual(r, 2.0)

    def test_stop_wins_when_one_bar_touches_both(self):
        r = st.simulate(100, 99, 102, path([[100, 102.5, 98.5, 101, 0]]), FREE)
        self.assertAlmostEqual(r, -1.0)

    def test_gap_through_the_stop_fills_at_the_open(self):
        r = st.simulate(100, 99, 102, path([[100, 100.5, 99.5, 100, 0], [98, 98.5, 97.5, 98, 0]]), FREE)
        self.assertAlmostEqual(r, -2.0)

    def test_no_exit_means_out_at_the_last_close(self):
        r = st.simulate(100, 99, None, path([[100, 100.8, 99.6, 100.4, 0], [100.4, 100.9, 100.2, 100.6, 0]]), FREE)
        self.assertAlmostEqual(r, 0.6)

    def test_breakeven_after_one_r(self):
        # +1.2R on the first bar, then a dip to 99.9 (under the entry, above the stop), close 100.5
        bars = [[100, 101.2, 99.8, 101, 0], [101, 101.1, 99.9, 100.5, 0]]
        self.assertAlmostEqual(st.simulate(100, 99, 103, path(bars), FREE, be=True), 0.0)   # out at the entry
        self.assertAlmostEqual(st.simulate(100, 99, 103, path(bars), FREE, be=False), 0.5)  # held to the close

    def test_costs_come_off_in_r(self):
        cost = st.CostModel(flat_pct=0.1)
        r = st.simulate(100, 99, 102, path([[100, 102.5, 100, 102, 0]]), cost)
        self.assertAlmostEqual(r, 2.0 - 0.1)

    def test_tiny_risk_is_skipped(self):
        self.assertIsNone(st.simulate(100, 99.99, 101, path([[100, 101, 99.995, 100.5, 0]]), FREE))

    def test_short_is_a_mirrored_long(self):
        # short at 100, stop 101, target 98: price falls to 97.9
        bars = [[100, 100.5, 99, 99.2, 0], [99.2, 99.4, 97.9, 98, 0]]
        m = st.mirror(bars)
        r = st.simulate(-100, -101, -98, path(m), FREE)
        self.assertAlmostEqual(r, 2.0)


class Helpers(unittest.TestCase):
    def test_clock_helpers(self):
        self.assertEqual(st.hhmm_to_min("09:15"), 555)
        self.assertEqual(st.min_to_hhmm(910), "15:10")

    def test_yahoo_symbol(self):
        self.assertEqual(st.ysym("RELIANCE"), "RELIANCE.NS")
        self.assertEqual(st.ysym("^NSEI"), "^NSEI")

    def test_terciles_and_buckets(self):
        self.assertIsNone(st.tercile_cuts(list(range(10))))   # under 30 values: no thirds
        cuts = st.tercile_cuts(list(range(30)))
        self.assertEqual(cuts, (10, 20))
        self.assertEqual(st.bucket(1, cuts), 0)
        self.assertEqual(st.bucket(15, cuts), 1)
        self.assertEqual(st.bucket(29, cuts), 2)
        self.assertIsNone(st.bucket(None, cuts))

    def test_short_rule_flags_use_the_short_scanner(self):
        c = st.key_to_config(("orb_short", 30, "10:30", "pct:0.5", None, False))
        f = st.flags_for(c, "15:10")
        self.assertIn("--side short", f["scan"])
        self.assertIn("--side short", f["exit"])
        self.assertNotIn("LONG breakouts only", f["scan"])

    def test_stats(self):
        s = st.stats([1.0, -1.0, 2.0, -1.0])
        self.assertEqual(s["n"], 4)
        self.assertAlmostEqual(s["avg_r"], 0.25)


if __name__ == "__main__":
    unittest.main()
