#!/usr/bin/env python3
"""Strategy study for NSE intraday opening-range trades. Standard library only.

    python3 study.py fetch                     # 5-minute bars for trader/universe.txt -> trader/cache/5m/
    python3 study.py fetch --symbols RELIANCE,TCS --limit 50
    python3 study.py run                       # backtest grid + features -> trader/study.json
    python3 study.py run --cost 0.12 --test-frac 0.33
    python3 study.py show                      # print the last study again
    python3 study.py rank                      # rank today's ORB hits (trader/watchlist.json) by the learned filter

fetch   Yahoo 5-minute bars (range 60d) for every symbol plus the NIFTY 50
        index (^NSEI). Sessions are MERGED into trader/cache/5m/<SYM>.json, so
        the history grows past Yahoo's 60 days every time you fetch: run it
        every evening and the study learns from more days.

run     Replays every stock-day in the cache under a grid of rules:
          opening range   5, 15 or 30 minutes from 9:15
          entry           the first 5-minute bar that CLOSES above the range
                          high, filled at that close, if it closes by the
                          cutoff (10:30, 11:30, 13:00 or 14:45)
          stop            range low, range midpoint, 0.5 % or 1 % under entry
          target          1R, 1.5R, 2R, 3R, or none (hold to flat-by)
          flat-by         out at the close of the bar ending --flat-by (15:10)
        plus a baseline: buy the 9:15 open with a 0.5 % / 1 % stop.
        Fills are pessimistic: a bar that touches stop and target counts as
        the stop; a gap through the stop fills at the bar's open; a target
        fills at the target, never better. Costs (--cost, % of the entry,
        round trip: STT, exchange and SEBI charges, stamp duty, GST,
        brokerage and slippage) come off every trade, in R.

        Walk-forward: the oldest (1 - test-frac) of the days are TRAIN, the
        rest TEST. The best rule is picked on TRAIN only, then reported on
        TEST, which it never saw. A rule that only works on TRAIN is a
        curve fit, and the report says so.

        Features known at the entry (gap from yesterday's close, range width
        in %, range volume vs the stock's usual, trend vs its 20-day average,
        NIFTY's move from the open to the entry) are cut into thirds on TRAIN;
        the best third of each, and the best pair, are checked on TEST.

rank    For each ORB hit in trader/watchlist.json (from scan.py orb), computes
        the same features from today's bars and says which pass the learned
        filter, best first. It is a sort order from past data, not a forecast.

Everything is history. 60 days is a short sample, the days are correlated
(the whole market moves together), and a rule that worked can stop working.
"""

import argparse
import array
import bisect
import datetime
import json
import math
import os
import statistics
import sys
import time
import urllib.error
import urllib.request

UA = "Mozilla/5.0 (compatible; day-trader-skill/2.0; +https://github.com/Jakeschincariol/day-trader-skill)"
HOSTS = ("query2", "query1")
PAUSE = 0.35
CACHE = "trader/cache/5m"
OUT = "trader/study.json"
IST = datetime.timedelta(hours=5, minutes=30)
OPEN_MIN = 9 * 60 + 15
NBARS = 75                      # 9:15 .. 15:25 bar starts
INDEX = "^NSEI"
EPOCH = datetime.datetime(1970, 1, 1)

OR_MINUTES = (5, 15, 30)
CUTOFFS = ("10:30", "11:30", "13:00", "14:45")
STOPS = ("or-low", "or-mid", "pct:0.5", "pct:1.0")
TARGETS = (1.0, 1.5, 2.0, 3.0, None)
MIN_RISK_PCT = 0.05             # same floor as trader-exit
FEATURES = (("gap", "gap from yesterday's close, %"),
            ("width", "opening-range width, % of entry"),
            ("rvol", "range volume vs the stock's median"),
            ("trend", "yesterday's close vs its 20-day average, %"),
            ("nifty", "NIFTY 50 from 9:15 to the entry, %"),
            ("nifty_gap", "NIFTY 50 gap at the open, %"),
            ("vix", "India VIX at yesterday's close"),
            ("breadth", "stocks above their 9:15 bar at the entry, %"))
BE_TARGETS = (2.0, 3.0, None)   # also tested with the stop moved to the entry once +1R trades
VIX = "^INDIAVIX"
DAILY = "trader/cache/daily"

# ---------------------------------------------------------------- Indian intraday charges
# Statutory rates and broker pricing follow Shubhamkumartrichy/claude-trading-skills-india,
# skills/trading-costs/scripts/charges.py (MIT License), rates as of 2026-10-31.
# Brokers change pricing: confirm against your contract note.
STT_INTRADAY_SELL = 0.00025     # 0.025 % on the sell leg
NSE_TXN = 0.0000307             # exchange transaction charge, each leg
SEBI_FEE = 10 / 1e7             # Rs 10 a crore, each leg
STAMP_INTRADAY_BUY = 0.00003    # 0.003 % on the buy leg
GST = 0.18                      # on brokerage + exchange + SEBI
BROKERS = {                     # brokerage per executed intraday order
    "groww": {"pct": 0.001, "cap": 20, "min": 5},
    "zerodha": {"pct": 0.0003, "cap": 20},
    "upstox": {"pct": 0.001, "cap": 20},
    "angelone": {"pct": 0.001, "cap": 20, "min": 5},
    "dhan": {"pct": 0.0003, "cap": 20},
}


def order_brokerage(p, value):
    b = value * p.get("pct", 0.0)
    if "cap" in p:
        b = min(b, p["cap"])
    if b > 0 and "min" in p:
        b = max(b, p["min"])
    return min(b, value * 0.025)            # exchange cap: 2.5 % of the order value


def intraday_charges(price, qty, broker):
    """Rupees for one intraday round trip (buy and sell at about the same price)."""
    v = price * qty
    brokerage = 2 * order_brokerage(BROKERS[broker], v)
    exch = 2 * v * NSE_TXN
    sebi = 2 * v * SEBI_FEE
    return brokerage + v * STT_INTRADAY_SELL + exch + sebi + v * STAMP_INTRADAY_BUY + GST * (brokerage + exch + sebi)


class CostModel(object):
    """Cost of a trade in R. Sized so the loss at the stop is about max_loss rupees, then
    charged the broker's real fees plus slippage on each leg. flat_pct overrides it all."""

    def __init__(self, broker="groww", max_loss=500.0, slip_bps=2.0, flat_pct=None):
        if broker not in BROKERS:
            raise StudyError("--broker must be one of %s" % ", ".join(BROKERS))
        self.broker, self.max_loss, self.slip, self.flat_pct = broker, max_loss, slip_bps / 1e4, flat_pct

    def r(self, entry, risk):
        if self.flat_pct is not None:
            return entry * self.flat_pct / 100.0 / risk
        qty = int(self.max_loss // risk)
        if qty < 1:
            return None                     # one share risks more than max_loss: not tradable
        return intraday_charges(entry, qty, self.broker) / (qty * risk) + 2 * self.slip * entry / risk

    def describe(self):
        if self.flat_pct is not None:
            return "flat %.2f%% a round trip" % self.flat_pct
        return "%s intraday charges at Rs %g max loss a trade, plus %g bps slippage a leg" % (
            self.broker.capitalize(), self.max_loss, self.slip * 1e4)


class StudyError(Exception):
    pass


# ---------------------------------------------------------------- small helpers

def hhmm_to_min(s):
    h, m = s.split(":")
    return int(h) * 60 + int(m)


def min_to_hhmm(m):
    return "%d:%02d" % (m // 60, m % 60)


def ysym(sym):
    s = sym.strip().upper()
    if s.startswith("^") or s.endswith((".NS", ".BO")):
        return s
    return s + ".NS"


def cache_name(sym):
    return sym.replace("^", "_IDX_").replace("&", "_AND_") + ".json"


def ist_now():
    return datetime.datetime.utcnow() + IST


def fmt_r(x):
    return "%+.3f" % x if x is not None else "   -  "


def target_label(t, be=False):
    return ("hold" if t is None else ("%gR" % t)) + ("+BE" if be else "")


def config_label(c):
    if c["setup"] == "open":
        return "buy 9:15 open, stop %s, target %s" % (c["stop"], target_label(c["target"], c.get("be")))
    side = "SHORT " if c["setup"] == "orb_short" else "LONG "
    return "%s%dm range, by %s, stop %s, tgt %s" % (
        side, c["or"], c["cutoff"], c["stop"], target_label(c["target"], c.get("be")))


def mirror(bars):
    """Prices negated (high and low swapped): a short trade becomes a long one on these bars."""
    return [None if b is None else [-b[0], -b[2], -b[1], -b[3], b[4]] for b in bars]


# ---------------------------------------------------------------- fetch

def http_json(path):
    last = None
    for host in HOSTS:
        url = "https://%s.finance.yahoo.com%s" % (host, path)
        for attempt in range(2):
            try:
                req = urllib.request.Request(url, headers={"User-Agent": UA})
                with urllib.request.urlopen(req, timeout=25) as r:
                    return json.loads(r.read().decode("utf-8", "replace"))
            except urllib.error.HTTPError as e:
                last = e
                if e.code == 429 and attempt == 0:
                    time.sleep(5)
                    continue
                if e.code == 404:
                    raise StudyError("Yahoo has no chart for this symbol")
                break
            except (urllib.error.URLError, OSError, ValueError) as e:
                last = e
                break
    raise StudyError("Yahoo: %s" % last)


def sessions_from_chart(doc):
    """v8 chart JSON -> {date: [[o,h,l,c,v] or None] * 75} in IST."""
    res = (doc.get("chart") or {}).get("result") or []
    if not res:
        raise StudyError("empty chart")
    res = res[0]
    ts = res.get("timestamp") or []
    q = ((res.get("indicators") or {}).get("quote") or [{}])[0]
    out = {}
    for i, t in enumerate(ts):
        vals = [q.get(k, [None] * len(ts))[i] for k in ("open", "high", "low", "close", "volume")]
        if any(v is None for v in vals[:4]):
            continue
        local = EPOCH + datetime.timedelta(seconds=int(t)) + IST
        k, rem = divmod(local.hour * 60 + local.minute - OPEN_MIN, 5)
        if rem or local.second or k < 0 or k >= NBARS:
            continue
        day = local.date().isoformat()
        out.setdefault(day, [None] * NBARS)[k] = [float(vals[0]), float(vals[1]), float(vals[2]),
                                                  float(vals[3]), float(vals[4] or 0)]
    return out


def load_cache(sym, folder=CACHE):
    p = os.path.join(folder, cache_name(sym))
    if not os.path.exists(p):
        return None
    with open(p, encoding="utf-8") as fh:
        return json.load(fh)


def save_cache(sym, sessions, folder=CACHE):
    os.makedirs(folder, exist_ok=True)
    old = load_cache(sym, folder) or {"symbol": sym, "sessions": {}}
    old["sessions"].update(sessions)
    old["updated"] = ist_now().strftime("%Y-%m-%d %H:%M IST")
    with open(os.path.join(folder, cache_name(sym)), "w", encoding="utf-8") as fh:
        json.dump(old, fh, separators=(",", ":"))
    return len(old["sessions"])


def daily_closes(doc):
    """v8 daily chart -> {IST date: close}."""
    res = ((doc.get("chart") or {}).get("result") or [None])[0]
    if not res:
        raise StudyError("empty daily chart")
    closes = ((res.get("indicators") or {}).get("quote") or [{}])[0].get("close") or []
    out = {}
    for t, c in zip(res.get("timestamp") or [], closes):
        if c is not None:
            out[(EPOCH + datetime.timedelta(seconds=int(t)) + IST).date().isoformat()] = round(float(c), 4)
    return out


def save_daily(name, closes, folder=DAILY):
    os.makedirs(folder, exist_ok=True)
    p = os.path.join(folder, cache_name(name))
    old = {}
    if os.path.exists(p):
        with open(p, encoding="utf-8") as fh:
            old = json.load(fh).get("closes", {})
    old.update(closes)
    with open(p, "w", encoding="utf-8") as fh:
        json.dump({"symbol": name, "closes": old}, fh, separators=(",", ":"))
    return len(old)


def read_universe(path):
    syms = []
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            s = line.split("|")[0].strip()
            if s and not s.startswith("#"):
                syms.append(s)
    return syms


def cmd_fetch(a):
    if a.symbols:
        syms = [s.strip().upper() for s in a.symbols.split(",") if s.strip()]
    else:
        if not os.path.exists(a.universe):
            raise StudyError("no %s: run scan.py universe first, or pass --symbols" % a.universe)
        syms = read_universe(a.universe)
    if a.limit:
        syms = syms[:a.limit]
    syms = [INDEX] + [s for s in syms if s != INDEX]
    now = ist_now()
    today = now.date().isoformat()
    live = now.weekday() < 5 and now.hour * 60 + now.minute < 15 * 60 + 35
    ok, failed, t0 = 0, [], time.time()
    for i, s in enumerate(syms):
        if i:
            time.sleep(a.pause)
        try:
            sess = sessions_from_chart(http_json("/v8/finance/chart/%s?range=60d&interval=5m"
                                                 % urllib.request.quote(ysym(s))))
        except StudyError as e:
            failed.append("%s (%s)" % (s, e))
            continue
        if live:
            sess.pop(today, None)          # today's session is not finished yet
        save_cache(s, sess, a.cache)
        ok += 1
        if not a.quiet and (i + 1) % 50 == 0:
            print("  %d of %d fetched (%.0fs)" % (i + 1, len(syms), time.time() - t0), file=sys.stderr)
    try:
        n_vix = save_daily(VIX, daily_closes(http_json("/v8/finance/chart/%s?range=2y&interval=1d"
                                                       % urllib.request.quote(VIX))), a.daily)
        vix_note = ", India VIX %d days" % n_vix
    except StudyError as e:
        vix_note = ", India VIX failed (%s)" % e
    print("Fetched %d of %d charts into %s in %.0fs%s%s." % (
        ok, len(syms), a.cache, time.time() - t0, ", today's unfinished session left out" if live else "", vix_note))
    if failed:
        print("Failed (%d): %s" % (len(failed), ", ".join(failed[:15]) + (" ..." if len(failed) > 15 else "")))
    return 0 if ok else 1


# ---------------------------------------------------------------- simulation

def or_volume(bars, n_or):
    """Volume of the range bars from 9:20 on (Yahoo gives NSE's 9:15 auction bar 0 volume).
    A 5-minute range uses the 9:20 bar, known once the earliest entry bar closes."""
    ks = range(1, max(n_or, 2))
    if any(bars[k] is None for k in ks):
        return None
    return sum(bars[k][4] for k in ks)


def full_session(bars):
    """A usable session: the first bar and at least 70 of 75 bars."""
    return bars and bars[0] is not None and sum(1 for b in bars if b is not None) >= 70


def first_index(prefix, level, lower):
    """First j with prefix[j] <= level (lower) or >= level (upper); prefix is monotone."""
    if lower:   # prefix is non-increasing: search on negatives
        j = bisect.bisect_left(prefix, -level)
    else:
        j = bisect.bisect_left(prefix, level)
    return j if j < len(prefix) else None


def simulate(entry, stop, target, path, cost, be=False):
    """path = make_path(...). -> net R after costs, or None if the trade cannot be taken.
    be: once a bar trades +1R, the stop moves to the entry from the next bar on."""
    risk = entry - stop
    if risk <= 0 or risk / abs(entry) * 100 < MIN_RISK_PCT:
        return None
    c = cost.r(abs(entry), risk)
    if c is None:
        return None
    opens, neg_min_low, max_high, last_close, lows = path
    js = first_index(neg_min_low, stop, True)
    jt = first_index(max_high, target, False) if target is not None else None
    if be:
        j1 = first_index(max_high, entry + risk, False)
        if j1 is not None and (js is None or j1 < js):
            jb = None
            for j in range(j1 + 1, len(lows)):
                if lows[j] <= entry:
                    jb = j
                    break
            if jt is not None and (jb is None or jt < jb):
                exit_px = target
            elif jb is not None:
                exit_px = min(entry, opens[jb])
            else:
                exit_px = last_close
            return (exit_px - entry) / risk - c
    if js is not None and (jt is None or js <= jt):
        exit_px = min(stop, opens[js])
    elif jt is not None:
        exit_px = target
    else:
        exit_px = last_close
    return (exit_px - entry) / risk - c


def make_path(bars, start, end):
    """Bars start..end inclusive (skipping holes) -> (opens, -prefix min low, prefix max high, last close, lows)."""
    opens, nlo, mhi, lows = [], [], [], []
    lo, hi, last = float("inf"), float("-inf"), None
    for k in range(start, end + 1):
        b = bars[k]
        if b is None:
            continue
        lo = min(lo, b[2])
        hi = max(hi, b[1])
        opens.append(b[0])
        nlo.append(-lo)
        mhi.append(hi)
        lows.append(b[2])
        last = b[3]
    return opens, nlo, mhi, last, lows


class Book(object):
    """Per-config results split by period: compact arrays of R and of feature ids."""

    def __init__(self):
        self.r = {}
        self.feats = [None]

    def feat_id(self, feat):
        self.feats.append(feat)
        return len(self.feats) - 1

    def add(self, key, period, value, fid=0):
        slot = self.r.get(key)
        if slot is None:
            slot = self.r[key] = {"train": (array.array("d"), array.array("l")),
                                  "test": (array.array("d"), array.array("l"))}
        vals, ids = slot[period]
        vals.append(value)
        ids.append(fid)

    def values(self, key, period):
        return list(self.r[key][period][0])

    def rows(self, key, period):
        vals, ids = self.r[key][period]
        return [(v, self.feats[i] or {}) for v, i in zip(vals, ids)]


def stats(vals):
    vals = [v for v in vals]
    n = len(vals)
    if not n:
        return {"n": 0}
    avg = sum(vals) / n
    sd = statistics.pstdev(vals) if n > 1 else 0.0
    return {"n": n, "avg_r": round(avg, 4), "win": round(sum(1 for v in vals if v > 0) / n, 3),
            "se": round(sd / math.sqrt(n), 4), "total_r": round(sum(vals), 2)}


def load_all(folder):
    data = {}
    if not os.path.isdir(folder):
        raise StudyError("no cache at %s: run study.py fetch first" % folder)
    for f in sorted(os.listdir(folder)):
        if f.endswith(".json"):
            with open(os.path.join(folder, f), encoding="utf-8") as fh:
                doc = json.load(fh)
            data[doc["symbol"]] = doc["sessions"]
    return data


def daily_context(sessions, extra_day=None):
    """date -> (prev_close, trend_pct or None, median range-volume by OR length from prior days).
    extra_day (today, still trading) gets the context from every full session before it."""
    days = sorted(d for d, b in sessions.items() if full_session(b) and d != extra_day)
    ctx, closes, orvols = {}, [], {m: [] for m in OR_MINUTES}

    def snap():
        prev = closes[-1] if closes else None
        trend = None
        if len(closes) >= 20:
            ma = sum(closes[-20:]) / 20.0
            trend = (prev / ma - 1) * 100
        med = {m: (statistics.median(orvols[m][-20:]) if len(orvols[m]) >= 5 else None) for m in OR_MINUTES}
        return prev, trend, med

    for d in days:
        bars = sessions[d]
        ctx[d] = snap()
        last = [b for b in bars if b is not None][-1]
        closes.append(last[3])
        for m in OR_MINUTES:
            n = m // 5
            v = or_volume(bars, n)
            if v:
                orvols[m].append(v)
    if extra_day:
        ctx[extra_day] = snap()
    return ctx


def orb_features(bars, n_or, e, entry, orh, orl, ctx_day, m, nifty, mkt=None):
    prev, trend, med = ctx_day
    mkt = mkt or {}
    f = {"gap": (bars[0][0] / prev - 1) * 100 if prev else None,
         "width": abs(orh - orl) / abs(entry) * 100,
         "rvol": (or_volume(bars, n_or) or 0) / med[m] if med.get(m) else None,
         "trend": trend, "nifty": None}
    if nifty and nifty[0] is not None and e < len(nifty) and nifty[e] is not None:
        f["nifty"] = (nifty[e][3] / nifty[0][0] - 1) * 100
    f["nifty_gap"] = mkt.get("nifty_gap")
    f["vix"] = mkt.get("vix")
    br = mkt.get("breadth")
    f["breadth"] = br[e] if br and e < len(br) else None
    return f


def breadth_by_bar(day_bars):
    """[bars of each stock that day] -> % of stocks whose close at bar k is above their 9:15 bar close."""
    out = []
    for k in range(NBARS):
        up = n = 0
        for bars in day_bars:
            if bars[0] is None or bars[k] is None:
                continue
            n += 1
            up += bars[k][3] > bars[0][3]
        out.append(100.0 * up / n if n >= 20 else None)
    return out


def load_daily(name, folder=DAILY):
    p = os.path.join(folder, cache_name(name))
    if not os.path.exists(p):
        return {}
    with open(p, encoding="utf-8") as fh:
        return json.load(fh).get("closes", {})


def prev_value(series, day):
    """The last value of a {date: value} series strictly before day."""
    ks = [d for d in series if d < day]
    return series[max(ks)] if ks else None


def market_context(nifty_all, vix_daily, stocks, days):
    """date -> {nifty_gap, vix, breadth[k]} for every study day."""
    nd = sorted(d for d, b in nifty_all.items() if b and b[0] is not None)
    out = {}
    for d in days:
        prev = [x for x in nd if x < d]
        gap = None
        if prev and nifty_all.get(d) and nifty_all[d][0] is not None:
            last = [b for b in nifty_all[prev[-1]] if b is not None][-1]
            gap = (nifty_all[d][0][0] / last[3] - 1) * 100
        out[d] = {"nifty_gap": gap, "vix": prev_value(vix_daily, d),
                  "breadth": breadth_by_bar([v[d] for v in stocks.values() if full_session(v.get(d))])}
    return out


def run_study(data, cost, test_frac, flat_by, vix_daily=None):
    flat_k = (hhmm_to_min(flat_by) - OPEN_MIN) // 5 - 1          # the bar that ends at flat_by
    nifty_all = data.get(INDEX, {})
    stocks = {s: v for s, v in data.items() if s != INDEX}
    all_days = sorted({d for v in stocks.values() for d, b in v.items() if full_session(b)})
    if len(all_days) < 15:
        raise StudyError("only %d sessions in the cache: fetch more first" % len(all_days))
    n_test = max(5, int(round(len(all_days) * test_frac)))
    split = all_days[-n_test]
    mctx = market_context(nifty_all, vix_daily or {}, stocks, all_days)
    book = Book()
    stockdays = 0
    for sym, sessions in stocks.items():
        ctx = daily_context(sessions)
        for d, bars in sessions.items():
            if not full_session(bars) or d not in ctx:
                continue
            stockdays += 1
            period = "test" if d >= split else "train"
            nifty = nifty_all.get(d)
            # baseline: buy the 9:15 open
            entry = bars[0][0]
            path = make_path(bars, 0, flat_k)
            for stop in ("pct:0.5", "pct:1.0"):
                sp = entry * (1 - float(stop[4:]) / 100)
                for t in TARGETS:
                    tp = None if t is None else entry + t * (entry - sp)
                    r = simulate(entry, sp, tp, path, cost)
                    if r is not None:
                        book.add(("open", 0, "9:15", stop, t, False), period, r)
            # opening-range breakouts, long (close above the high) and short (close below the low)
            for setup, sb in (("orb", bars), ("orb_short", mirror(bars))):
              for m in OR_MINUTES:
                n_or = m // 5
                if any(sb[k] is None for k in range(n_or)):
                    continue
                orh = max(sb[k][1] for k in range(n_or))
                orl = min(sb[k][2] for k in range(n_or))
                e = None
                for k in range(n_or, flat_k):
                    if sb[k] is not None and sb[k][3] > orh:
                        e = k
                        break
                if e is None:
                    continue
                entry = sb[e][3]
                close_min = OPEN_MIN + 5 * (e + 1)
                path = make_path(sb, e + 1, flat_k)
                if path[3] is None:
                    continue
                feat = orb_features(bars, n_or, e, abs(entry), abs(orh), abs(orl), ctx[d], m, nifty, mctx.get(d))
                feat["time"] = close_min
                fid = book.feat_id(feat)
                cuts_ok = [c for c in CUTOFFS if close_min <= hhmm_to_min(c)]
                if not cuts_ok:
                    continue
                if True:
                    for stop in STOPS:
                        if stop == "or-low":
                            sp = orl
                        elif stop == "or-mid":
                            sp = (orh + orl) / 2.0
                        else:
                            sp = entry - abs(entry) * float(stop[4:]) / 100
                        name = stop if setup == "orb" else stop.replace("or-low", "or-high")
                        for t in TARGETS:
                            tp = None if t is None else entry + t * (entry - sp)
                            for be in ((False, True) if t in BE_TARGETS else (False,)):
                                r = simulate(entry, sp, tp, path, cost, be)
                                if r is not None:
                                    for cutoff in cuts_ok:
                                        book.add((setup, m, cutoff, name, t, be), period, r, fid)
    return book, all_days, split, stockdays


def key_to_config(key):
    setup, m, cutoff, stop, t, be = key
    return {"setup": setup, "or": m, "cutoff": cutoff, "stop": stop, "target": t, "be": be}


def flags_for(c, flat_by):
    if c["setup"] not in ("orb", "orb_short"):
        return None
    stop = c["stop"]
    side = " --side short" if c["setup"] == "orb_short" else ""
    target = "%gR" % c["target"] if c["target"] is not None else "3R"
    return {"scan": "scan.py orb --or-minutes %d --until %s%s" % (c["or"], c["cutoff"], side),
            "entry": "entry.py check TICKER --setup orb --or-minutes %d%s --write" % (c["or"], side),
            "exit": "exit.py plan --stop %s --target %s --flat-by %s%s --write%s" % (
                stop, target, flat_by, side, "" if c["target"] is not None else
                "   (the study held to flat-by with no target; 3R stands in)")
                + ("   then move the stop to the entry once price is +1R (by hand)" if c.get("be") else ""),
            "timemachine": "timemachine.py run --until %s --write" % flat_by,
            "config": {"no_entries_after": c["cutoff"], "flat_by": flat_by}}


def tercile_cuts(vals):
    v = sorted(x for x in vals if x is not None)
    if len(v) < 30:
        return None
    return v[len(v) // 3], v[2 * len(v) // 3]


def bucket(x, cuts):
    if x is None or cuts is None:
        return None
    return 0 if x < cuts[0] else (1 if x < cuts[1] else 2)


def feature_study(book, key):
    """Feature thirds for one config: cut on train, scored on train and test."""
    out = {}
    tr, te = book.rows(key, "train"), book.rows(key, "test")
    for name, _ in FEATURES + (("time", "entry bar close, minutes"),):
        cuts = tercile_cuts([f.get(name) for _, f in tr])
        if not cuts:
            continue
        b = {}
        for period, rs in (("train", tr), ("test", te)):
            for i in range(3):
                vals = [r for r, f in rs if bucket(f.get(name), cuts) == i]
                b.setdefault(i, {})[period] = stats(vals)
        best = max(range(3), key=lambda i: b[i]["train"].get("avg_r", -9) if b[i]["train"]["n"] >= 20 else -9)
        out[name] = {"cuts": [round(c, 3) for c in cuts], "buckets": b, "best": best}
    # best pair, chosen on train
    names = list(out)
    pair, pair_best = None, None
    for i in range(len(names)):
        for j in range(i + 1, len(names)):
            a, bname = names[i], names[j]
            ca, cb = out[a]["cuts"], out[bname]["cuts"]
            ba, bb = out[a]["best"], out[bname]["best"]
            sel = [r for r, f in tr if bucket(f.get(a), ca) == ba and bucket(f.get(bname), cb) == bb]
            if len(sel) < 25:
                continue
            # A filter whose conditions never happen on TEST days cannot be checked. Skipping it
            # uses only the COUNT of test trades, never their results, so the pick stays blind.
            test_sel = [r for r, f in te if bucket(f.get(a), ca) == ba and bucket(f.get(bname), cb) == bb]
            if len(test_sel) < 25:
                continue
            s = stats(sel)
            if pair_best is None or s["avg_r"] > pair_best["avg_r"]:
                pair_best, pair = s, {"features": [a, bname], "buckets": [ba, bb], "train": s,
                                      "test": stats(test_sel)}
    return out, pair


def bucket_text(name, cuts, i):
    lo, hi = cuts
    unit = "" if name in ("rvol", "time") else "%"
    if name == "time":
        return ["before %s" % min_to_hhmm(int(lo)), "%s to %s" % (min_to_hhmm(int(lo)), min_to_hhmm(int(hi))),
                "%s or later" % min_to_hhmm(int(hi))][i]
    return ["under %.2f%s" % (lo, unit), "%.2f%s to %.2f%s" % (lo, unit, hi, unit), "%.2f%s or more" % (hi, unit)][i]


def cmd_run(a):
    data = load_all(a.cache)
    t0 = time.time()
    cost = CostModel(a.broker, a.max_loss, a.slippage_bps, a.cost)
    book, days, split, stockdays = run_study(data, cost, a.test_frac, a.flat_by, load_daily(VIX, a.daily))
    rows = []
    for key in book.r:
        rows.append({"config": key_to_config(key), "train": stats(book.values(key, "train")),
                     "test": stats(book.values(key, "test"))})
    eligible = [x for x in rows if x["train"]["n"] >= a.min_trades and x["config"]["setup"] in ("orb", "orb_short")]
    if not eligible:
        raise StudyError("no rule had %d train trades: fetch more symbols or lower --min-trades" % a.min_trades)
    eligible.sort(key=lambda x: -x["train"]["avg_r"])
    best = eligible[0]
    bkey = tuple(best["config"][k] for k in ("setup", "or", "cutoff", "stop", "target", "be"))
    feats, pair = feature_study(book, bkey)
    opens = sorted([x for x in rows if x["config"]["setup"] == "open"], key=lambda x: -x["train"]["avg_r"])
    by_or = {}
    for m in OR_MINUTES:
        for setup in ("orb", "orb_short"):
            cand = [x for x in eligible if x["config"]["or"] == m and x["config"]["setup"] == setup]
            if cand:
                by_or["%d%s" % (m, "s" if setup == "orb_short" else "")] = cand[0]
    tested_positive = sum(1 for x in eligible if x["test"].get("avg_r", -1) > 0)
    doc = {"generated": ist_now().strftime("%Y-%m-%d %H:%M IST"), "symbols": len(data) - (INDEX in data),
           "sessions": len(days), "first_day": days[0], "last_day": days[-1], "test_from": split,
           "stock_days": stockdays, "cost_pct": a.cost, "costs": cost.describe(), "broker": a.broker,
           "max_loss": a.max_loss, "slippage_bps": a.slippage_bps, "flat_by": a.flat_by, "min_trades": a.min_trades,
           "rules_tested": len(rows), "rules_positive_on_test": tested_positive, "rules_eligible": len(eligible),
           "best": dict(best, label=config_label(best["config"]), flags=flags_for(best["config"], a.flat_by)),
           "top": [dict(x, label=config_label(x["config"])) for x in eligible[:12]],
           "by_or_minutes": {str(m): dict(x, label=config_label(x["config"])) for m, x in by_or.items()},
           "open_baseline": [dict(x, label=config_label(x["config"])) for x in opens[:3]],
           "features": feats, "pair_filter": pair, "seconds": round(time.time() - t0, 1)}
    os.makedirs(os.path.dirname(a.out) or ".", exist_ok=True)
    with open(a.out, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, indent=1)
    print_report(doc)
    print("Wrote %s." % a.out)
    return 0


def verdict(test):
    if not test.get("n"):
        return "no test trades"
    lo = test["avg_r"] - 2 * test["se"]
    hi = test["avg_r"] + 2 * test["se"]
    if lo > 0:
        return "positive on unseen days, beyond the noise band"
    if hi < 0:
        return "LOSES on unseen days"
    return "inside the noise band on unseen days: no proven edge"


def print_report(doc):
    w = print
    w("Strategy study, NSE 5-minute bars: %d stocks, %d sessions (%s to %s), %s stock-days." % (
        doc["symbols"], doc["sessions"], doc["first_day"], doc["last_day"], "{:,}".format(doc["stock_days"])))
    w("TRAIN = days before %s, TEST = %s onward (never used to pick). Flat by %s." % (
        doc["test_from"], doc["test_from"], doc["flat_by"]))
    w("Costs: %s." % (doc.get("costs") or "flat %.2f%% a round trip" % doc["cost_pct"]))
    w("%d rules tested; %d with %d+ train trades; %d of those were positive on TEST." % (
        doc["rules_tested"], doc["rules_eligible"], doc["min_trades"], doc["rules_positive_on_test"]))
    w("")
    w("Top rules by TRAIN average R (net of costs), with their TEST result:")
    w("  %-52s %6s %8s %6s | %6s %8s %6s" % ("rule", "n", "avg R", "win", "n", "avg R", "win"))
    for x in doc["top"]:
        tr, te = x["train"], x["test"]
        w("  %-52s %6d %8s %5.0f%% | %6d %8s %5.0f%%" % (
            x["label"][:52], tr["n"], fmt_r(tr["avg_r"]), 100 * tr["win"], te.get("n", 0),
            fmt_r(te.get("avg_r")), 100 * te.get("win", 0)))
    w("")
    b = doc["best"]
    w("PICKED ON TRAIN: %s" % b["label"])
    w("  train: %d trades, avg %s R, win %.0f%%" % (b["train"]["n"], fmt_r(b["train"]["avg_r"]), 100 * b["train"]["win"]))
    if b["test"].get("n"):
        w("  test:  %d trades, avg %s R (+-%.3f), win %.0f%%  -> %s" % (
            b["test"]["n"], fmt_r(b["test"]["avg_r"]), 2 * b["test"]["se"], 100 * b["test"]["win"], verdict(b["test"])))
    w("")
    w("Opening-range length (best rule for each, picked on train):")
    for m, x in sorted(doc["by_or_minutes"].items(), key=lambda kv: (kv[0].endswith("s"), int(kv[0].rstrip("s")))):
        w("  %-52s train %s  test %s" % (x["label"][:52], fmt_r(x["train"]["avg_r"]), fmt_r(x["test"].get("avg_r"))))
    if doc["open_baseline"]:
        x = doc["open_baseline"][0]
        w("  Buying the 9:15 open (best of its variants): %s, train %s, test %s" % (
            x["label"], fmt_r(x["train"]["avg_r"]), fmt_r(x["test"].get("avg_r"))))
    w("")
    w("What the picked rule's trades had in common (thirds cut on TRAIN, avg R train / test):")
    for name, label in FEATURES + (("time", "entry time"),):
        f = doc["features"].get(name)
        if name == "vix" and f:
            label = "India VIX at yesterday's close"
        if not f:
            continue
        parts = []
        for i in range(3):
            bk = f["buckets"][str(i)] if str(i) in f["buckets"] else f["buckets"][i]
            parts.append("%s: %s / %s%s" % (bucket_text(name, f["cuts"], i), fmt_r(bk["train"].get("avg_r")),
                                             fmt_r(bk["test"].get("avg_r")), " *" if i == f["best"] else ""))
        w("  %-46s %s" % (label, " | ".join(parts)))
    p = doc.get("pair_filter")
    if p:
        fa, fb = p["features"]
        w("")
        w("Best two-feature filter on TRAIN: %s %s AND %s %s" % (
            fa, bucket_text(fa, doc["features"][fa]["cuts"], p["buckets"][0]),
            fb, bucket_text(fb, doc["features"][fb]["cuts"], p["buckets"][1])))
        w("  train: %d trades, avg %s R | test: %d trades, avg %s R -> %s" % (
            p["train"]["n"], fmt_r(p["train"]["avg_r"]), p["test"].get("n", 0), fmt_r(p["test"].get("avg_r")),
            verdict(p["test"])))
    w("")
    fl = b.get("flags")
    if fl:
        w("Settings for tomorrow (from the picked rule):")
        w("  python scan.py %s" % fl["scan"].split("scan.py ", 1)[1])
        w("  python entry.py %s" % fl["entry"].split("entry.py ", 1)[1])
        w("  python exit.py %s" % fl["exit"].split("exit.py ", 1)[1])
        w("  python timemachine.py %s" % fl["timemachine"].split("timemachine.py ", 1)[1])
    w("History, not a forecast: %d sessions is a short sample and the stocks move together." % doc["sessions"])


def cmd_show(a):
    if not os.path.exists(a.out):
        raise StudyError("no %s: run study.py run first" % a.out)
    with open(a.out, encoding="utf-8") as fh:
        print_report(json.load(fh))
    return 0


# ---------------------------------------------------------------- rank today's hits

def live_breadth(symbols, today):
    """% of symbols above their 9:15 bar close, by bar, from Yahoo spark (20 symbols a request)."""
    first, by_k = {}, [[] for _ in range(NBARS)]
    rows = {}
    for i in range(0, len(symbols), 20):
        batch = [ysym(x) for x in symbols[i:i + 20]]
        if i:
            time.sleep(PAUSE)
        try:
            doc = http_json("/v7/finance/spark?symbols=%s&range=1d&interval=5m"
                            % urllib.request.quote(",".join(batch), safe=","))
        except StudyError:
            continue
        for r in ((doc.get("spark") or {}).get("result") or []):
            resp = (r.get("response") or [None])[0] or {}
            ts = resp.get("timestamp") or []
            cl = (((resp.get("indicators") or {}).get("quote") or [{}])[0]).get("close") or []
            bars = [None] * NBARS
            for t, c in zip(ts, cl):
                local = EPOCH + datetime.timedelta(seconds=int(t)) + IST
                k, rem = divmod(local.hour * 60 + local.minute - OPEN_MIN, 5)
                if c is None or rem or local.date().isoformat() != today or not 0 <= k < NBARS:
                    continue
                bars[k] = c
            rows[r.get("symbol")] = bars
    out = []
    for k in range(NBARS):
        up = n = 0
        for bars in rows.values():
            if bars[0] is None or bars[k] is None:
                continue
            n += 1
            up += bars[k] > bars[0]
        out.append(100.0 * up / n if n >= 20 else None)
    return out


def cmd_rank(a):
    if not os.path.exists(a.out):
        raise StudyError("no %s: run study.py run first" % a.out)
    with open(a.out, encoding="utf-8") as fh:
        doc = json.load(fh)
    universe = read_universe(a.universe) if os.path.exists(a.universe) else []
    if a.all:
        syms = universe
        if not syms:
            raise StudyError("no %s: run scan.py universe first" % a.universe)
    else:
        if not os.path.exists(a.watchlist):
            raise StudyError("no %s: run scan.py orb first (or use --all)" % a.watchlist)
        with open(a.watchlist, encoding="utf-8") as fh:
            wl = json.load(fh)
        hits = wl.get("hits") or wl.get("watchlist") or []
        syms = [h.get("symbol") or h.get("ticker") for h in hits if isinstance(h, dict)]
        syms = [s.replace(".NS", "") for s in syms if s]
        if not syms:
            raise StudyError("no hits in %s" % a.watchlist)
    best = doc["best"]["config"]
    m, n_or = best["or"], best["or"] // 5
    feats_cfg, pair = doc["features"], doc.get("pair_filter")
    today = ist_now().date().isoformat()
    try:
        nifty = sessions_from_chart(http_json("/v8/finance/chart/%s?range=1d&interval=5m"
                                              % urllib.request.quote(INDEX))).get(today)
    except StudyError:
        nifty = None
    mkt = {"vix": prev_value(load_daily(VIX, a.daily), today), "nifty_gap": None, "breadth": None}
    ncache = load_cache(INDEX, a.cache)
    if nifty and nifty[0] is not None and ncache:
        prev_days = sorted(d for d, b in ncache["sessions"].items() if d < today and b and b[0] is not None)
        if prev_days:
            last = [b for b in ncache["sessions"][prev_days[-1]] if b is not None][-1]
            mkt["nifty_gap"] = (nifty[0][0] / last[3] - 1) * 100
    if not a.no_breadth and universe:
        mkt["breadth"] = live_breadth(universe, today)
    out = []
    for i, s in enumerate(syms if a.all else syms[:a.max]):
        if i:
            time.sleep(PAUSE)
        try:
            bars = sessions_from_chart(http_json("/v8/finance/chart/%s?range=1d&interval=5m"
                                                 % urllib.request.quote(ysym(s)))).get(today)
        except StudyError:
            continue
        if not bars or any(bars[k] is None for k in range(n_or)):
            continue
        cached = load_cache(s, a.cache)
        sessions = dict(cached["sessions"]) if cached else {}
        sessions[today] = bars
        ctx = daily_context(sessions, extra_day=today)
        if today not in ctx:
            continue
        sb = mirror(bars) if best["setup"] == "orb_short" else bars
        orh = max(sb[k][1] for k in range(n_or))
        orl = min(sb[k][2] for k in range(n_or))
        e = None
        for k in range(n_or, NBARS):
            if sb[k] is not None and sb[k][3] > orh:
                e = k
                break
        if e is None or OPEN_MIN + 5 * (e + 1) > hhmm_to_min(best["cutoff"]):
            continue
        entry, orh, orl = abs(sb[e][3]), abs(orh), abs(orl)
        if orh < orl:
            orh, orl = orl, orh
        f = orb_features(bars, n_or, e, entry, orh, orl, ctx[today], m, nifty, mkt)
        f["time"] = OPEN_MIN + 5 * (e + 1)
        passes = []
        for name in (pair["features"] if pair else []):
            cuts = feats_cfg[name]["cuts"]
            want = pair["buckets"][pair["features"].index(name)]
            passes.append(bucket(f.get(name), cuts) == want)
        score = 0.0
        for name, fc in feats_cfg.items():
            bi = bucket(f.get(name), fc["cuts"])
            if bi is None:
                continue
            bk = fc["buckets"].get(str(bi)) or fc["buckets"].get(bi)
            score += bk["train"].get("avg_r", 0) or 0
        out.append({"symbol": s, "entry_time": min_to_hhmm(OPEN_MIN + 5 * (e + 1)), "entry": round(entry, 2),
                    "or_high": round(orh, 2), "or_low": round(orl, 2),
                    "features": {k: (round(v, 2) if isinstance(v, float) else v) for k, v in f.items()},
                    "pair_filter": all(passes) if passes else None, "score": round(score, 3)})
    out.sort(key=lambda x: (not x["pair_filter"], -x["score"]))
    print("Today's %dm-range %s by %s, ranked by the study (%s, %d sessions of history)." % (
        m, "breakdowns (SHORT side)" if best["setup"] == "orb_short" else "breakouts", best["cutoff"],
        doc["generated"], doc["sessions"]))
    if pair:
        print("Filter: %s." % " AND ".join("%s %s" % (n, bucket_text(n, feats_cfg[n]["cuts"], b))
                                           for n, b in zip(pair["features"], pair["buckets"])))
    if mkt.get("vix") is not None or mkt.get("nifty_gap") is not None:
        print("Market: India VIX %s, NIFTY gap %s." % (
            "%.2f" % mkt["vix"] if mkt.get("vix") is not None else "-",
            "%+.2f%%" % mkt["nifty_gap"] if mkt.get("nifty_gap") is not None else "-"))
    print("  %-12s %6s %10s %8s %8s %6s %7s %7s %8s  %s" % ("symbol", "time", "entry", "gap%", "width%", "rvol",
                                                        "trend%", "nifty%", "breadth%", "filter / score"))
    for x in out:
        f = x["features"]
        g = lambda k: ("%.2f" % f[k]) if f.get(k) is not None else "-"
        print("  %-12s %6s %10.2f %8s %8s %6s %7s %7s %8s  %s / %+.3f" % (
            x["symbol"], x["entry_time"], x["entry"], g("gap"), g("width"), g("rvol"), g("trend"), g("nifty"),
            g("breadth"),
            {True: "PASS", False: "no", None: "-"}[x["pair_filter"]], x["score"]))
    with open(a.rank_out, "w", encoding="utf-8") as fh:
        json.dump({"generated": ist_now().strftime("%Y-%m-%d %H:%M IST"), "ranked": out}, fh, indent=1)
    print("Wrote %s. A sort order from past data, not a forecast." % a.rank_out)
    return 0 if out else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description="Strategy study for NSE opening-range trades (trader-study).")
    sub = ap.add_subparsers(dest="cmd")
    p = sub.add_parser("fetch", help="5-minute bars into the cache (merges, so history grows)")
    p.add_argument("--universe", default="trader/universe.txt")
    p.add_argument("--symbols")
    p.add_argument("--limit", type=int)
    p.add_argument("--cache", default=CACHE)
    p.add_argument("--pause", type=float, default=PAUSE)
    p.add_argument("--daily", default=DAILY)
    p.add_argument("--quiet", action="store_true")
    p = sub.add_parser("run", help="backtest the grid, learn features -> trader/study.json")
    p.add_argument("--cache", default=CACHE)
    p.add_argument("--cost", type=float, default=None,
                   help="flat round-trip cost, %% of entry; overrides the broker model")
    p.add_argument("--broker", default="groww", help="groww (default), zerodha, upstox, angelone, dhan")
    p.add_argument("--max-loss", type=float, default=500.0,
                   help="rupees lost at the stop per trade; sets the size, so the charges (500)")
    p.add_argument("--slippage-bps", type=float, default=2.0, help="slippage a leg, basis points (2)")
    p.add_argument("--daily", default=DAILY)
    p.add_argument("--test-frac", type=float, default=0.33)
    p.add_argument("--flat-by", default="15:10")
    p.add_argument("--min-trades", type=int, default=150)
    p.add_argument("--out", default=OUT)
    p = sub.add_parser("show", help="print the last study")
    p.add_argument("--out", default=OUT)
    p = sub.add_parser("rank", help="rank today's ORB hits by the learned filter")
    p.add_argument("--out", default=OUT)
    p.add_argument("--watchlist", default="trader/watchlist.json")
    p.add_argument("--cache", default=CACHE)
    p.add_argument("--max", type=int, default=60)
    p.add_argument("--rank-out", default="trader/rank.json")
    p.add_argument("--universe", default="trader/universe.txt")
    p.add_argument("--all", action="store_true",
                   help="check every universe stock instead of the watchlist (needed for a SHORT rule; slow)")
    p.add_argument("--no-breadth", action="store_true", help="skip the market-breadth fetch")
    p.add_argument("--daily", default=DAILY)
    a = ap.parse_args(argv)
    if not a.cmd:
        ap.print_help()
        return 1
    try:
        return {"fetch": cmd_fetch, "run": cmd_run, "show": cmd_show, "rank": cmd_rank}[a.cmd](a)
    except StudyError as e:
        print("study.py: %s" % e, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
