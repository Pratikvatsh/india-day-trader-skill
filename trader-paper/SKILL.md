---
name: trader-paper
description: >-
  Paper-trading journal for Indian (NSE) intraday trades. Logs a planned trade
  (from trader-exit's plan.json or by hand) with its size from a rupee max
  loss, settles it after the close from real 5-minute bars with the same
  pessimistic rules as trader-study (stop first on a two-sided bar, gap fills
  at the open, out by flat-by), charges the broker's real intraday fees
  (Groww by default) and slippage, and keeps running stats against what the
  study expected. Has a circuit breaker: daily rupee loss, trades per day and
  a cooldown after a losing streak. Never places an order. Use when the user
  says "paper trade", "log this trade", "track my trades", "how did my paper
  trades do", "settle today's trades", "can I take another trade", "journal",
  or after /trader-exit during a paper-trading day.
metadata:
  short-description: "Paper-trading journal for NSE intraday trades: logs, settles from real 5-minute bars with Indian charges, keeps stats, stops the day after big losses. Never places orders."
  argument-hint: "[add|resolve|list|stats|check]"
---

# trader-paper

`${CLAUDE_SKILL_DIR}` below is this skill's folder (where this SKILL.md lives); the other trader-*
skills are its sibling folders. Run commands from the user's project folder, which holds `trader/`.
On Windows, use `python` where a command says `python3`.

Tool: `paper.py` next to this file. Needs `trader-study` installed beside it
(it borrows the bar download and the cost model). Run it from the user's
project folder; the journal is `trader/paper.json`.

## The paper-trading day

1. 9:00 IST: `study.py fetch` (if it did not run last evening), then
   `study.py run`. Read the TEST line of the picked rule first.
2. From the first signal time: `scan.py orb` (with `--side short` for a SHORT
   rule), then `/trader-entry`, `/trader-exit`, `/trader-timemachine --until 15:10`.
3. Before logging: `python3 "${CLAUDE_SKILL_DIR}/paper.py" check` must print OK.
4. Log it: `python3 "${CLAUDE_SKILL_DIR}/paper.py" add` reads `trader/plan.json`. By hand:

   ```bash
   python3 "${CLAUDE_SKILL_DIR}/paper.py" add --symbol TCS --side short --entry 3120 --stop 3135.6 --target 3073.2 --time 9:50
   ```

   `--time` is the close time of the signal bar (the entry). The trade is
   settled from the next bar on. Nothing goes to Groww or any broker.
5. After flat-by (15:10) or the close: `python3 "${CLAUDE_SKILL_DIR}/paper.py" resolve`.
6. `python3 "${CLAUDE_SKILL_DIR}/paper.py" stats`: results, with the study's TEST average beside them.

## Commands

| command | what it does |
|---|---|
| `add` | logs a trade, sized to lose about `max_loss` rupees at the stop |
| `resolve [--date D] [--all]` | settles open trades from Yahoo 5-minute bars |
| `list` | every trade with its exit reason, net rupees and R |
| `stats` | trades, win rate, average R after costs, rupee P&L, longest losing run |
| `check [--date D]` | circuit breaker: OK, or STOP with the reason |

Example `resolve` line:

```
#1 SHORT IIFL: stop at 537.73 (15:10). Gross -Rs 498.48, charges Rs 122.32, net -Rs 620.80 = -1.25R.
```

## Settings (trader/config.json)

| key | default | meaning |
|---|---|---|
| `max_loss` (or `max_loss_per_trade_usd`) | 500 | rupees lost at the stop; sets the size |
| `max_daily_loss` (or `max_daily_loss_usd`) | 3 x max_loss | losses plus open risk that stop the day |
| `max_trades_per_day` | 3 | trades logged per day |
| `max_losing_streak` | 3 | losses in a row that end the day |
| `broker_india` | groww | groww, zerodha, upstox, angelone or dhan, for charges |
| `slippage_bps` | 2 | slippage a leg, basis points |
| `flat_by` | 15:10 | latest exit, before the broker's MIS square-off |

## How a trade settles

Same rules as trader-study, so paper and backtest numbers can be compared:

- A bar that touches both the stop and the target counts as the stop.
- A bar that opens through the stop fills at its open (worse than the stop).
- The target fills at the target. Otherwise the trade exits at the close of
  the bar that ends at flat-by.
- Charges: brokerage per order (Groww 0.1 % capped at Rs 20, min Rs 5), STT
  0.025 % on the sell leg, exchange and SEBI fees, stamp duty on the buy leg,
  GST, plus slippage on both legs.

## Rules for Claude

- Paper only. Never place, and never offer to place, a real order from here.
- Report results plainly, losses first if there are losses. Under 30 trades,
  say the sample is too small to judge.
- If `check` says STOP, do not log another trade that day.
- Compare the paper average R with the study's TEST average R. If paper is
  much worse, say so: fills, timing or discipline may be the gap.

## Safety

Education and tooling, not financial advice. A paper result is not a promise
of a real one: real fills can be worse. Before any real order the user gives
their own yes and places it with their own hands on their broker app.
