---
name: trader-study
description: >-
  Strategy study for Indian (NSE) intraday trades. Learns from past 5-minute
  bars of the Nifty 500 which opening-range rule worked, long (close above the
  range) and short (close below it): range length (5, 15 or 30 minutes from
  9:15), latest entry time, stop (range low, midpoint, 0.5 % or 1 %) and target
  (1R to 3R, or hold to flat-by, with or without breakeven at +1R), after the
  broker's real intraday charges, against buying the 9:15 open. Picks the rule
  on older days and grades it on newer days it never saw, so a curve fit shows
  up as one. Finds what the winners shared (gap, range width, volume, trend,
  NIFTY, India VIX, breadth, entry time) and ranks today's breakouts by it.
  Use when the user says "learn from past data", "when should I enter",
  "should I buy at 9:15", "best stop loss", "backtest", "what worked lately",
  "rank today's breakouts", or before the Indian market opens.
metadata:
  short-description: "Backtests NSE opening-range rules on Nifty 500 5-minute bars with real Indian charges, graded on unseen days, and ranks today's signals. Use for backtest or what worked lately."
  argument-hint: "[fetch|run|show|rank]"
---

# trader-study

`${CLAUDE_SKILL_DIR}` below is this skill's folder (where this SKILL.md lives); the other trader-*
skills are its sibling folders. Run commands from the user's project folder, which holds `trader/`.
On Windows, use `python` where a command says `python3`.

India only (NSE, 9:15 AM to 3:30 PM IST). Tool: `study.py` next to this file.
Run it from the user's project folder: it reads and writes `trader/`.

## Daily routine

Evening (after 3:35 PM IST), or before the open:

```bash
python3 "${CLAUDE_SKILL_DIR}/../trader-scanner/scan.py" universe        # once: Nifty 500 -> trader/universe.txt
python3 "${CLAUDE_SKILL_DIR}/study.py" fetch            # ~4 min, merges new days into trader/cache/5m
python3 "${CLAUDE_SKILL_DIR}/study.py" run              # -> trader/study.json + report
```

Morning, after the picked range has formed and at least one bar closed past it:

```bash
python3 "${CLAUDE_SKILL_DIR}/../trader-scanner/scan.py" orb --or-minutes <M> --until <cutoff>   # add --side short for a SHORT rule
python3 "${CLAUDE_SKILL_DIR}/study.py" rank             # today's hits, filter PASS first
```

Then take ONE ranked hit through the usual chain with the study's flags (printed
at the end of `run`, also in `trader/study.json` -> `best.flags`):
`/trader-entry` -> `/trader-exit` -> `/trader-timemachine --until 15:10` ->
`/trader-budget` -> `/trader-risk`. The user places any order on their broker.

## Options

`run`: `--broker groww|zerodha|upstox|angelone|dhan` (default groww),
`--max-loss` rupees lost at the stop, used to size each backtest trade (500),
`--slippage-bps` a leg (2), `--cost X` (flat X % a round trip instead),
`--test-frac` (0.33), `--flat-by` (15:10).
`rank`: `--watchlist` (default trader/watchlist.json), `--all` (every universe
stock), `--no-breadth` (skip the live breadth fetch).

## What to tell the user

- Lead with the TEST line of the picked rule and its verdict. If it says
  "LOSES on unseen days" or "no proven edge", say that plainly first: the
  honest answer may be "no rule in this grid made money lately".
- "Should I enter at 9:15?" Answer from the report's comparison of buying
  the 9:15 open against each range length, with the numbers.
- A filter that is great on TRAIN and bad on TEST is a curve fit. Do not
  recommend it.
- Costs are the broker's real intraday charges for a trade sized to lose
  `--max-loss` rupees at the stop (default Rs 500, broker groww): brokerage
  0.1 % per order capped at Rs 20 (min Rs 5), STT 0.025 % on the sell leg,
  exchange, SEBI, stamp and GST, plus `--slippage-bps` (2) a leg. Rates follow
  Shubhamkumartrichy/claude-trading-skills-india (MIT), as of 2026-10-31.
  Small trades pay far more in R: ask the user's real max loss per trade and
  re-run with `--max-loss`. `--cost X` forces a flat X % instead.
- Fills are pessimistic: a bar that touches both stop and target counts as
  the stop. A gap through the stop fills at the open.
- Exits also tested with the stop moved to the entry once price trades +1R
  ("+BE" in the rule name). The exit tool cannot do that move: tell the user
  to move the stop by hand.
- Features: gap, range width, relative volume, trend, NIFTY move to the entry,
  NIFTY gap, India VIX (yesterday's close) and market breadth (% of stocks above
  their 9:15 bar at the entry).
- If the picked rule is SHORT: run `scan.py orb --side short --or-minutes M
  --until HH:MM` for the breakdowns, or `study.py rank --all` (checks every
  universe stock, slow). trader-risk blocks shorts unless `"allow_short": true`.
  Intraday shorts must be squared off the same day (MIS).
- Paper trades go in `/trader-paper`; compare its stats with the study's TEST
  number before anyone risks money.
- Run `study.py run --cost 0` too: if rules only work with zero costs, the
  costs are eating the edge, and the user should know.
- Never call it a prediction. It is how the rule did on the recent past.
  Never tell the user which stock to buy or how much: give the ranked list and
  the rule's numbers, and the choice stays theirs.

## Safety

Education and tooling, not financial advice. The study describes the past; it
cannot see tomorrow. Nothing here places an order: the user decides, and any
real order needs the user's own yes and their own hands on their broker app.
