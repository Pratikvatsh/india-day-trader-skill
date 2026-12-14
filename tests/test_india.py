"""India mode (the default): NSE hours, holidays, symbols, the short-side scanner
and the hand-entered broker ticket. Offline."""

import datetime
import io
import json
import os
import shutil
import tempfile
import unittest
from contextlib import redirect_stdout

from _load import ROOT, load


class Hours(unittest.TestCase):
    def test_scanner_uses_nse_hours_and_holidays(self):
        scan = load("trader-scanner", "scan", "IN")
        self.assertEqual(scan.MARKET, "IN")
        self.assertEqual((scan.OPEN.hour, scan.OPEN.minute), (9, 15))
        self.assertEqual((scan.CLOSE.hour, scan.CLOSE.minute), (15, 30))
        self.assertIn("2026-01-26", scan.NYSE_HOLIDAYS)   # Republic Day
        self.assertIn("2026-11-10", scan.NYSE_HOLIDAYS)   # Diwali Balipratipada
        self.assertNotIn("2026-07-03", scan.NYSE_HOLIDAYS)  # a US-only holiday

    def test_us_mode_is_still_new_york(self):
        scan = load("trader-scanner", "scan", "US")
        self.assertEqual((scan.OPEN.hour, scan.OPEN.minute), (9, 30))

    def test_exit_and_entry_default_to_the_india_flat_by(self):
        for folder, name in (("trader-exit", "exit"), ("trader-entry", "entry")):
            mod = load(folder, name, "IN")
            self.assertEqual(mod.FLAT_BY_DEFAULT, "15:10", name)

    def test_ist_offset_has_no_daylight_saving(self):
        scan = load("trader-scanner", "scan", "IN")
        for month in (1, 7):
            utc = datetime.datetime(2026, month, 15, 4, 0)
            self.assertEqual(scan.eastern_offset(utc), 5.5)


class HolidayFile(unittest.TestCase):
    """trader/nse_holidays.json adds next year's NSE list without a code change."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.path = os.path.join(self.tmp, "nse_holidays.json")
        os.environ["TRADER_NSE_HOLIDAYS"] = self.path

    def tearDown(self):
        os.environ.pop("TRADER_NSE_HOLIDAYS", None)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def write(self, text):
        with open(self.path, "w", encoding="utf-8") as fh:
            fh.write(text)

    def test_no_file_means_2026_only(self):
        risk = load("trader-risk", "check", "IN")
        self.assertEqual(risk.CALENDAR_YEARS, (2026,))
        self.assertEqual(risk.NSE_HOLIDAYS_EXTRA, {})

    def test_file_adds_dates_and_the_year(self):
        self.write(json.dumps({"holidays": {"2027-01-26": "Republic Day", "2027-04-14": "Ambedkar Jayanti"}}))
        for folder, name in (("trader-risk", "check"), ("trader-alerts", "alerts"), ("trader-exit", "exit")):
            mod = load(folder, name, "IN")
            self.assertIn("2027-01-26", mod.NYSE_HOLIDAYS, name)
            self.assertIn("2026-01-26", mod.NYSE_HOLIDAYS, name)     # the built-in list stays
            if hasattr(mod, "CALENDAR_YEARS"):                       # exit.py has no year list
                self.assertEqual(mod.CALENDAR_YEARS, (2026, 2027), name)
        scan = load("trader-scanner", "scan", "IN")
        self.assertIn("2027-04-14", scan.NYSE_HOLIDAYS)

    def test_bad_dates_are_skipped(self):
        self.write(json.dumps({"2027-01-26": "Republic Day", "2027-02-30": "no such day", "soon": "x"}))
        risk = load("trader-risk", "check", "IN")
        self.assertEqual(risk.NSE_HOLIDAYS_EXTRA, {"2027-01-26": "Republic Day"})

    def test_broken_json_falls_back(self):
        self.write("{not json")
        err = io.StringIO()
        from contextlib import redirect_stderr
        with redirect_stderr(err):
            risk = load("trader-risk", "check", "IN")
        self.assertEqual(risk.CALENDAR_YEARS, (2026,))
        self.assertIn("not valid JSON", err.getvalue())

    def test_us_mode_ignores_the_file(self):
        self.write(json.dumps({"2027-01-26": "Republic Day"}))
        scan = load("trader-scanner", "scan", "US")
        self.assertNotIn("2027-01-26", scan.NYSE_HOLIDAYS)


class Symbols(unittest.TestCase):
    def test_yahoo_symbols(self):
        scan = load("trader-scanner", "scan", "IN")
        self.assertEqual(scan._ysym("reliance"), "RELIANCE.NS")
        self.assertEqual(scan._ysym("TCS.BO"), "TCS.BO")
        self.assertEqual(scan._ysym("^NSEI"), "^NSEI")
        self.assertEqual(scan._ysym("M&M"), "M&M.NS")

    def test_risk_accepts_nse_tickers(self):
        check = load("trader-risk", "check", "IN")
        for t in ("M&M", "BAJAJ-AUTO", "RELIANCE.NS", "TCS.BO", "3MINDIA"):
            self.assertRegex(t, check.TICKER, t)


def bars_from(prices, start=datetime.datetime(2026, 12, 15, 9, 15)):
    """prices: [(o, h, l, c)] -> scanner bars, five minutes apart."""
    out = []
    for i, (o, h, l, c) in enumerate(prices):
        out.append({"start": start + datetime.timedelta(minutes=5 * i), "o": o, "h": h, "l": l, "c": c, "v": 1000})
    return out


class ShortScanner(unittest.TestCase):
    RANGE = [(100, 101, 99, 100.5), (100.5, 101.5, 99.5, 100), (100, 100.8, 99.2, 99.8)]

    def setUp(self):
        self.scan = load("trader-scanner", "scan", "IN")

    def tearDown(self):
        self.scan.ORB_SIDE = "long"

    def test_short_side_finds_the_first_close_below_the_range_low(self):
        s = self.scan
        s.ORB_SIDE = "short"
        bars = bars_from(self.RANGE + [(99.5, 99.6, 99.1, 99.3), (99.3, 99.4, 98.6, 98.9), (98.9, 99, 98, 98.2)])
        self.assertTrue(s.orb_candidate(bars, 3))
        hit = s.orb_hit(bars, 3)
        self.assertEqual(hit["side"], "short")
        self.assertEqual(hit["price"], 98.9)        # 99.3 is not below 99.0; 98.9 is
        self.assertEqual(hit["bar_index"], 4)
        self.assertEqual(hit["or_low"], 99.0)
        self.assertEqual(hit["at"], "9:40 AM")         # bar 4 runs 9:35 to 9:40
        self.assertLess(hit["pct_over"], 0)

    def test_long_side_output_is_unchanged(self):
        s = self.scan
        bars = bars_from(self.RANGE + [(100.5, 102, 100.4, 101.8)])
        hit = s.orb_hit(bars, 3)
        self.assertNotIn("side", hit)
        self.assertEqual(hit["price"], 101.8)

    def test_short_side_ignores_breakouts_up(self):
        s = self.scan
        s.ORB_SIDE = "short"
        bars = bars_from(self.RANGE + [(100.5, 102, 100.4, 101.8)])
        self.assertFalse(s.orb_candidate(bars, 3))
        self.assertIsNone(s.orb_hit(bars, 3))


class BrokerTicket(unittest.TestCase):
    ORDER = {"symbol": "RELIANCE", "side": "buy", "qty": 71, "type": "limit", "limit_price": 1326.5,
             "time_in_force": "day", "order_class": "bracket", "stop_loss_stop_price": 1319.5,
             "take_profit_limit_price": 1340.5}

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.tmp, "trader"))
        with open(os.path.join(self.tmp, "trader", "orders.json"), "w") as fh:
            json.dump({"orders": [self.ORDER]}, fh)
        self.cwd = os.getcwd()
        os.chdir(self.tmp)

    def tearDown(self):
        os.chdir(self.cwd)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def show(self, cfg):
        with open("trader/config.json", "w") as fh:
            json.dump(cfg, fh)
        ticket = load("trader-broker", "ticket", "IN")
        buf = io.StringIO()
        with redirect_stdout(buf):
            ticket.main(["show", "--now", "2026-12-15 10:00"])
        return buf.getvalue()

    def test_india_ticket_is_entered_by_hand_never_by_a_tool(self):
        out = self.show({"paper": False, "broker_india": "Groww"})
        self.assertIn("Groww", out)
        self.assertIn("Claude never places it", out)
        self.assertNotIn("place_stock_order", out)
        self.assertNotIn("Alpaca", out)

    def test_paper_ticket_points_to_the_journal(self):
        out = self.show({"paper": True})
        self.assertIn("PAPER", out)
        self.assertIn("/trader-paper", out)

    def test_india_example_config_is_paper_and_long_only(self):
        with open(os.path.join(ROOT, "trader-budget", "config.india.example.json")) as fh:
            cfg = json.load(fh)
        self.assertIs(cfg["paper"], True)
        self.assertIs(cfg["allow_short"], False)
        self.assertEqual(cfg["flat_by"], "15:10")
        self.assertLessEqual(cfg["no_entries_after"], "14:45")


if __name__ == "__main__":
    unittest.main()
