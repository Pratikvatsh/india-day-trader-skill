"""trader-paper: sizing, settling from bars, stats and the circuit breaker. Offline."""

import io
import json
import os
import shutil
import tempfile
import unittest
from contextlib import redirect_stdout

from _load import load

paper = load("trader-paper", "paper", "IN")
st = paper.load_study()


def day(entry_bar=6, after=()):
    """75 flat bars at 100, with `after` bars placed right after the entry bar."""
    bars = [[100, 100.2, 99.8, 100, 1000] for _ in range(75)]
    for i, b in enumerate(after):
        bars[entry_bar + 1 + i] = list(b) + [1000]
    return bars


def read(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def write(path, doc):
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(doc, fh)


def trade(side="buy", entry=100.0, stop=99.0, target=102.0, time="9:50", qty=500):
    risk = abs(entry - stop)
    return {"symbol": "TEST", "side": side, "entry": entry, "stop": stop, "target": target,
            "date": "2026-12-15", "entry_time": time, "flat_by": "15:10", "qty": qty,
            "risk_per_share": risk, "risk_rs": risk * qty, "status": "open"}


class Settle(unittest.TestCase):
    def test_target(self):
        r = paper.settle(trade(), day(after=[[100, 102.5, 99.9, 102.2]]), st, {})
        self.assertEqual((r["reason"], r["exit"], r["exit_time"]), ("target", 102.0, "9:55"))

    def test_stop_first_on_a_two_sided_bar(self):
        r = paper.settle(trade(), day(after=[[100, 102.5, 98.5, 101]]), st, {})
        self.assertEqual((r["reason"], r["exit"]), ("stop", 99.0))

    def test_gap_through_the_stop(self):
        r = paper.settle(trade(), day(after=[[100, 100.1, 99.9, 100], [98, 98.2, 97.5, 98]]), st, {})
        self.assertEqual((r["reason"], r["exit"]), ("stop (gap)", 98))

    def test_flat_by_exit_ignores_bars_after_it(self):
        bars = day()
        bars[70] = [100, 100.6, 99.9, 100.5, 1000]     # 15:05 to 15:10: the last bar counted
        bars[71] = [100.5, 103, 100.5, 103, 1000]      # 15:10 to 15:15: after flat-by
        r = paper.settle(trade(), bars, st, {})
        self.assertEqual((r["reason"], r["exit"], r["exit_time"]), ("flat-by", 100.5, "15:10"))

    def test_short_side(self):
        t = trade(side="sell", entry=100, stop=101, target=98)
        r = paper.settle(t, day(after=[[100, 100.4, 97.8, 98.1]]), st, {})
        self.assertEqual((r["reason"], r["exit"]), ("target", 98))
        r = paper.settle(t, day(after=[[100, 101.3, 99.9, 101]]), st, {})
        self.assertEqual((r["reason"], r["exit"]), ("stop", 101))

    def test_signal_bar_itself_is_not_counted(self):
        bars = day()
        bars[6] = [100, 105, 95, 100, 1000]            # 9:45 to 9:50, the entry bar
        r = paper.settle(trade(), bars, st, {})
        self.assertEqual(r["reason"], "flat-by")

    def test_times(self):
        self.assertEqual(paper.hhmm("9:50"), 590)
        self.assertEqual(paper.hhmm("1:05 PM"), 785)
        self.assertEqual(paper.hhmm("12:30 PM"), 750)


class Journal(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.cwd = os.getcwd()
        os.chdir(self.tmp)

    def tearDown(self):
        os.chdir(self.cwd)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_cli(self, *args):
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = paper.main(list(args))
        return code, buf.getvalue()

    def add(self, **kw):
        args = ["add", "--symbol", kw.get("symbol", "TCS"), "--side", kw.get("side", "buy"),
                "--entry", str(kw.get("entry", 3120)), "--stop", str(kw.get("stop", 3110)),
                "--target", str(kw.get("target", 3140)), "--time", "9:50", "--date", "2026-12-15"]
        return self.run_cli(*args)

    def test_add_sizes_from_max_loss(self):
        code, out = self.add()
        self.assertEqual(code, 0)
        j = read("trader/paper.json")
        self.assertEqual(j["trades"][0]["qty"], 50)       # Rs 500 / Rs 10 a share
        self.assertIn("Nothing was sent to a broker", out)

    def test_add_reads_the_exit_plan(self):
        os.makedirs("trader")
        write("trader/plan.json", {"symbol": "INFY", "side": "buy", "entry": 1500, "stop": 1495, "target": 1510,
                                   "date": "2026-12-15", "entry_time": "9:50 AM", "flat_by": "15:10"})
        code, _ = self.run_cli("add")
        self.assertEqual(code, 0)
        self.assertEqual(read("trader/paper.json")["trades"][0]["qty"], 100)

    def test_wrong_side_stop_is_refused(self):
        code, _ = self.add(stop=3130)
        self.assertEqual(code, 1)
        self.assertFalse(os.path.exists("trader/paper.json"))

    def test_circuit_breaker_trades_per_day(self):
        for s in ("A", "B", "C"):
            self.add(symbol=s)
        code, out = self.run_cli("check", "--date", "2026-12-15")
        self.assertEqual(code, 1)
        self.assertIn("STOP", out)

    def test_circuit_breaker_daily_loss_and_streak(self):
        os.makedirs("trader")
        closed = [dict(trade(), id=i + 1, status="closed", net=-600.0, r=-1.2, reason="stop", charges=100.0)
                  for i in range(2)]
        write("trader/paper.json", {"trades": closed})
        code, out = self.run_cli("check", "--date", "2026-12-15")
        self.assertEqual(code, 0, out)                    # Rs 1,200 lost, limit Rs 1,500
        write("trader/config.json", {"max_daily_loss": 1000})
        code, out = self.run_cli("check", "--date", "2026-12-15")
        self.assertEqual(code, 1)
        self.assertIn("daily limit", out)

    def test_stats_and_list(self):
        os.makedirs("trader")
        rows = [dict(trade(), id=1, status="closed", net=900.0, r=1.8, reason="target", charges=60.0),
                dict(trade(), id=2, status="closed", net=-560.0, r=-1.12, reason="stop", charges=60.0)]
        write("trader/paper.json", {"trades": rows})
        code, out = self.run_cli("stats")
        self.assertIn("2 trades", out)
        self.assertIn("wins 1 (50%)", out)
        self.assertIn("too few to judge", out)
        code, out = self.run_cli("list")
        self.assertIn("target", out)


if __name__ == "__main__":
    unittest.main()
