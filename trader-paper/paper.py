#!/usr/bin/env python3
"""Paper-trading journal for NSE intraday trades. Standard library only.

    python3 paper.py add                          # log trader/plan.json (from trader-exit) as a paper trade
    python3 paper.py add --symbol TCS --side sell --entry 3120 --stop 3135.6 --target 3073.2 --time 9:50
    python3 paper.py resolve                      # settle today's open trades from 5-minute bars
    python3 paper.py resolve --date 2026-12-15
    python3 paper.py list                         # every trade
    python3 paper.py stats                        # results, against what the study expected
    python3 paper.py check                        # may I take another trade today? (circuit breaker)

add       Writes the trade to trader/paper.json with its size: whole shares so the loss
          at the stop is about --max-loss rupees (default: config max_loss, else 500).
          Nothing is sent to any broker. Taking the trade is the user's own act.

resolve   For each open trade of the day, reads Yahoo 5-minute bars from the bar after
          the entry and settles it the same way trader-study does, so paper and
          backtest are comparable: stop first if a bar touches both, a gap through
          the stop fills at the bar's open, the target fills at the target, else out
          at the close of the bar ending at flat_by. Charges come from the broker's
          real intraday pricing (trader-study's cost model) plus slippage.

stats     Trades, win rate, average R net of costs, rupee P&L, longest losing run,
          and the gap between the paper average R and the study's TEST average R.

check     Circuit breaker from trader/config.json: max_daily_loss (rupees, default 3 x
          max_loss), max_trades_per_day (3) and a cooldown after max_losing_streak
          (3) losses in a row (the rest of that day). Prints OK or STOP with the reason.
"""

import argparse
import datetime
import importlib.util
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
STUDY_PY = os.path.join(HERE, "..", "trader-study", "study.py")
JOURNAL = "trader/paper.json"
CONFIG = "trader/config.json"
PLAN = "trader/plan.json"
STUDY_JSON = "trader/study.json"


class PaperError(Exception):
    pass


def load_study():
    """trader-study's data and cost helpers (sibling skill)."""
    if not os.path.exists(STUDY_PY):
        raise PaperError("trader-study is not installed next to trader-paper (%s)" % STUDY_PY)
    spec = importlib.util.spec_from_file_location("trader_study", STUDY_PY)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def read_json(path, default):
    if os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    return default


def write_json(path, doc):
    d = os.path.dirname(path)
    if d:
        os.makedirs(d, exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, indent=1)
    os.replace(tmp, path)


def config():
    c = read_json(CONFIG, {})
    max_loss = float(c.get("max_loss") or c.get("max_loss_per_trade") or c.get("max_loss_per_trade_usd") or 500)
    return {"max_loss": max_loss, "broker": c.get("broker_india") or c.get("paper_broker") or "groww",
            "slippage_bps": float(c.get("slippage_bps", 2)),
            "max_daily_loss": float(c.get("max_daily_loss") or c.get("max_daily_loss_usd") or 3 * max_loss),
            "max_trades_per_day": int(c.get("max_trades_per_day") or 3),
            "max_losing_streak": int(c.get("max_losing_streak") or 3),
            "flat_by": c.get("flat_by") or "15:10"}


def hhmm(text):
    """'9:50', '09:50', '9:50 AM', '1:05 PM' -> minutes after midnight."""
    t = str(text).strip().upper()
    pm = t.endswith("PM")
    t = t.replace("AM", "").replace("PM", "").strip()
    h, m = t.split(":")
    h, m = int(h), int(m)
    if pm and h < 12:
        h += 12
    return h * 60 + m


def rs(x):
    return ("-" if x < 0 else "") + "Rs " + "{:,.2f}".format(abs(x))


# ---------------------------------------------------------------- add

def cmd_add(a, st):
    cfg = config()
    if a.symbol:
        if None in (a.entry, a.stop, a.target, a.time):
            raise PaperError("give --entry, --stop, --target and --time with --symbol")
        side = "sell" if a.side in ("sell", "short") else "buy"
        t = {"symbol": a.symbol.upper().replace(".NS", ""), "side": side, "entry": a.entry, "stop": a.stop,
             "target": a.target, "date": a.date or st.ist_now().date().isoformat(),
             "entry_time": a.time, "flat_by": a.flat_by or cfg["flat_by"], "source": "flags"}
    else:
        plan = read_json(a.plan, None)
        if not plan:
            raise PaperError("no %s: run trader-exit first, or give --symbol ..." % a.plan)
        t = {"symbol": plan["symbol"].upper().replace(".NS", ""), "side": plan.get("side", "buy"),
             "entry": plan["entry"], "stop": plan["stop"], "target": plan.get("target"), "date": plan["date"],
             "entry_time": plan.get("entry_time"), "flat_by": a.flat_by or plan.get("flat_by") or cfg["flat_by"],
             "setup": plan.get("setup"), "source": a.plan}
    short = t["side"] in ("sell", "short")
    risk = (t["stop"] - t["entry"]) if short else (t["entry"] - t["stop"])
    if risk <= 0:
        raise PaperError("the stop is on the wrong side of the entry")
    if t["target"] is not None and ((t["target"] >= t["entry"]) if short else (t["target"] <= t["entry"])):
        raise PaperError("the target is on the wrong side of the entry")
    max_loss = a.max_loss or cfg["max_loss"]
    qty = a.qty or int(max_loss // risk)
    if qty < 1:
        raise PaperError("one share risks %s, more than the Rs %g max loss" % (rs(risk), max_loss))
    j = read_json(a.journal, {"trades": []})
    tid = max([x["id"] for x in j["trades"]] or [0]) + 1
    t.update(id=tid, qty=qty, risk_per_share=round(risk, 2), risk_rs=round(risk * qty, 2), status="open",
             added_at=st.ist_now().strftime("%Y-%m-%d %H:%M IST"), note=a.note or "")
    j["trades"].append(t)
    write_json(a.journal, j)
    print("Paper trade #%d logged: %s %d %s at %s, stop %s, target %s, entry %s, out by %s." % (
        tid, "SHORT" if short else "BUY", qty, t["symbol"], t["entry"], t["stop"], t["target"],
        t["entry_time"], t["flat_by"]))
    print("Risk at the stop about %s. Nothing was sent to a broker. Settle it after the close: paper.py resolve" % rs(risk * qty))
    return 0


# ---------------------------------------------------------------- resolve

def settle(t, bars, st, cfg):
    """bars: that day's 75 five-minute bars [o,h,l,c,v] or None. -> dict of results, or None if not yet decidable."""
    short = t["side"] in ("sell", "short")
    k0 = (hhmm(t["entry_time"]) - st.OPEN_MIN) // 5          # first bar after the entry bar
    k_end = (hhmm(t["flat_by"]) - st.OPEN_MIN) // 5 - 1        # the bar that ends at flat_by
    sb = st.mirror(bars) if short else bars
    sgn = -1 if short else 1
    entry, stop = sgn * t["entry"], sgn * t["stop"]
    target = None if t["target"] is None else sgn * t["target"]
    risk = entry - stop
    for k in range(k0, k_end + 1):
        b = sb[k] if k < len(sb) else None
        if b is None:
            continue
        o, h, l, c = b[0], b[1], b[2], b[3]
        when = st.min_to_hhmm(st.OPEN_MIN + 5 * (k + 1))
        if l <= stop:
            return {"exit": sgn * min(stop, o), "exit_time": when, "reason": "stop" + (" (gap)" if o < stop else "")}
        if target is not None and h >= target:
            return {"exit": sgn * target, "exit_time": when, "reason": "target"}
    seen = [sb[k] for k in range(k0, min(k_end, len(sb) - 1) + 1) if sb[k] is not None]
    if not seen:
        return None
    return {"exit": sgn * seen[-1][3], "exit_time": t["flat_by"], "reason": "flat-by"}


def cmd_resolve(a, st):
    cfg = config()
    j = read_json(a.journal, {"trades": []})
    day = a.date or st.ist_now().date().isoformat()
    now = st.ist_now()
    todo = [t for t in j["trades"] if t["status"] == "open" and (t["date"] == day or a.all)]
    if not todo:
        print("No open paper trades for %s." % day)
        return 0
    done = 0
    for t in todo:
        flat_min = hhmm(t["flat_by"])
        if t["date"] == now.date().isoformat() and now.hour * 60 + now.minute < flat_min + 5:
            print("#%d %s: still inside the session (out by %s); resolve after that." % (t["id"], t["symbol"], t["flat_by"]))
            continue
        try:
            doc = st.http_json("/v8/finance/chart/%s?range=1mo&interval=5m" % st.urllib.request.quote(st.ysym(t["symbol"])))
            bars = st.sessions_from_chart(doc).get(t["date"])
        except st.StudyError as e:
            print("#%d %s: no data (%s)" % (t["id"], t["symbol"], e))
            continue
        if not bars:
            print("#%d %s: no bars for %s yet" % (t["id"], t["symbol"], t["date"]))
            continue
        r = settle(t, bars, st, cfg)
        if r is None:
            print("#%d %s: no bars after the entry yet" % (t["id"], t["symbol"]))
            continue
        short = t["side"] in ("sell", "short")
        gross = (t["entry"] - r["exit"]) * t["qty"] if short else (r["exit"] - t["entry"]) * t["qty"]
        charges = st.intraday_charges(t["entry"], t["qty"], cfg["broker"]) + \
            2 * cfg["slippage_bps"] / 1e4 * t["entry"] * t["qty"]
        net = gross - charges
        t.update(status="closed", exit=round(r["exit"], 2), exit_time=r["exit_time"], reason=r["reason"],
                 gross=round(gross, 2), charges=round(charges, 2), net=round(net, 2),
                 r=round(net / t["risk_rs"], 3), resolved_at=now.strftime("%Y-%m-%d %H:%M IST"))
        done += 1
        print("#%d %s %s: %s at %s (%s). Gross %s, charges %s, net %s = %+.2fR." % (
            t["id"], "SHORT" if short else "BUY", t["symbol"], r["reason"], t["exit"], r["exit_time"],
            rs(gross), rs(charges), rs(net), t["r"]))
    write_json(a.journal, j)
    print("Settled %d of %d." % (done, len(todo)))
    return 0


# ---------------------------------------------------------------- list / stats / check

def cmd_list(a, st):
    j = read_json(a.journal, {"trades": []})
    if not j["trades"]:
        print("No paper trades yet.")
        return 0
    print("  %3s %-10s %-5s %-10s %5s %9s %9s %9s  %-8s %10s %7s" % (
        "id", "date", "side", "symbol", "qty", "entry", "stop", "target", "status", "net", "R"))
    for t in j["trades"]:
        print("  %3d %-10s %-5s %-10s %5d %9.2f %9.2f %9s  %-8s %10s %7s" % (
            t["id"], t["date"], "SHORT" if t["side"] in ("sell", "short") else "BUY", t["symbol"], t["qty"],
            t["entry"], t["stop"], "%.2f" % t["target"] if t["target"] is not None else "-",
            t.get("reason") or t["status"], rs(t["net"]) if "net" in t else "-",
            "%+.2f" % t["r"] if "r" in t else "-"))
    return 0


def streak(closed):
    run = worst = 0
    for t in closed:
        run = run + 1 if t["net"] < 0 else 0
        worst = max(worst, run)
    return run, worst


def cmd_stats(a, st):
    j = read_json(a.journal, {"trades": []})
    closed = [t for t in j["trades"] if t["status"] == "closed"]
    if not closed:
        print("No settled paper trades yet. Log with paper.py add, settle with paper.py resolve.")
        return 0
    n = len(closed)
    wins = sum(1 for t in closed if t["net"] > 0)
    avg_r = sum(t["r"] for t in closed) / n
    net = sum(t["net"] for t in closed)
    charges = sum(t["charges"] for t in closed)
    cur, worst = streak(closed)
    days = sorted({t["date"] for t in closed})
    print("Paper trading: %d trades over %d days (%s to %s)." % (n, len(days), days[0], days[-1]))
    print("  wins %d (%.0f%%), average %+.3f R net of costs, net %s (charges paid %s)." % (
        wins, 100.0 * wins / n, avg_r, rs(net), rs(charges)))
    print("  by exit: %s." % ", ".join("%s %d" % (k, sum(1 for t in closed if t["reason"].startswith(k)))
                                     for k in ("target", "stop", "flat-by")))
    print("  losing run now %d, longest %d." % (cur, worst))
    sd = read_json(STUDY_JSON, None)
    if sd:
        te = sd["best"]["test"]
        print("  The study expected %+.3f R a trade (TEST, %d trades) for %s." % (
            te.get("avg_r", 0), te.get("n", 0), sd["best"]["label"]))
    if n < 30:
        print("  %d trades is too few to judge: one lucky or unlucky trade moves the average a lot. Keep going to 30+." % n)
    return 0


def cmd_check(a, st):
    cfg = config()
    j = read_json(a.journal, {"trades": []})
    day = a.date or st.ist_now().date().isoformat()
    today = [t for t in j["trades"] if t["date"] == day]
    closed = [t for t in today if t["status"] == "closed"]
    lost = -sum(min(0, t["net"]) for t in closed)
    open_risk = sum(t["risk_rs"] for t in today if t["status"] == "open")
    cur, _ = streak([t for t in j["trades"] if t["status"] == "closed" and t["date"] == day])
    reasons = []
    if len(today) >= cfg["max_trades_per_day"]:
        reasons.append("%d trades today, limit %d" % (len(today), cfg["max_trades_per_day"]))
    if lost + open_risk >= cfg["max_daily_loss"]:
        reasons.append("lost %s plus %s still at risk, daily limit %s" % (rs(lost), rs(open_risk), rs(cfg["max_daily_loss"])))
    if cur >= cfg["max_losing_streak"]:
        reasons.append("%d losses in a row today: cool down for the rest of the day" % cur)
    if reasons:
        print("STOP: " + "; ".join(reasons) + ".")
        return 1
    print("OK: %d of %d trades today, %s lost, %s at risk, daily limit %s." % (
        len(today), cfg["max_trades_per_day"], rs(lost), rs(open_risk), rs(cfg["max_daily_loss"])))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="Paper-trading journal (trader-paper). Never places an order.")
    ap.add_argument("--journal", default=JOURNAL)
    sub = ap.add_subparsers(dest="cmd")
    p = sub.add_parser("add", help="log a paper trade (from trader/plan.json or flags)")
    p.add_argument("--plan", default=PLAN)
    p.add_argument("--symbol")
    p.add_argument("--side", default="buy", choices=["buy", "long", "sell", "short"])
    p.add_argument("--entry", type=float)
    p.add_argument("--stop", type=float)
    p.add_argument("--target", type=float)
    p.add_argument("--time", help="entry bar close time, e.g. 9:50")
    p.add_argument("--date")
    p.add_argument("--flat-by")
    p.add_argument("--qty", type=int)
    p.add_argument("--max-loss", type=float)
    p.add_argument("--note")
    p = sub.add_parser("resolve", help="settle open trades from 5-minute bars")
    p.add_argument("--date")
    p.add_argument("--all", action="store_true", help="every open trade, any date")
    sub.add_parser("list", help="every paper trade")
    sub.add_parser("stats", help="results against the study")
    p = sub.add_parser("check", help="circuit breaker: may I take another trade today?")
    p.add_argument("--date")
    a = ap.parse_args(argv)
    if not a.cmd:
        ap.print_help()
        return 1
    try:
        st = load_study()
    except PaperError as e:
        print("paper.py: %s" % e, file=sys.stderr)
        return 1
    try:
        return {"add": cmd_add, "resolve": cmd_resolve, "list": cmd_list, "stats": cmd_stats,
                "check": cmd_check}[a.cmd](a, st)
    except (PaperError, st.StudyError) as e:
        print("paper.py: %s" % e, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
