# India Day Trader skill for Claude

13 Claude skills for intraday trading on NSE and BSE: scan the Nifty 500, time entries and exits in IST, backtest the rules on real 5-minute bars with real Indian charges, and paper trade before you risk a rupee.

> **Made for Indian traders and the NSE.** Everything works out of the box for the Indian market: NSE hours (9:15 to 15:30 IST), NSE trading holidays, NSE symbols (`RELIANCE`, `M&M`, `BAJAJ-AUTO`), Nifty 50/100/200/500 stock lists, India VIX, prices in rupees, Indian intraday charges (STT, stamp duty, GST, SEBI and exchange fees), Indian brokers (Groww, Zerodha, Upstox, Angel One, Dhan) and an exit before the broker's MIS auto square-off. BSE symbols work too (add `.BO`). You don't need to set anything to trade Indian stocks.

This is the India edition of Jake Schincariol's [day-trader-skill](https://github.com/Jakeschincariol/day-trader-skill) (MIT). The original eleven skills now run on NSE hours, holidays, symbols and rupees by default. Two skills are new: **trader-study**, a walk-forward backtester for opening-range rules on the Nifty 500, and **trader-paper**, a paper-trading journal with a circuit breaker.

The pack never places an order. It tells you what the rules say; you decide, and you enter any order yourself in your broker app.

## Install

In Claude Code:

```
/plugin marketplace add Pratikvatsh/india-day-trader-skill
/plugin install india-day-trader-skill@india-day-trader-skill
```

Or copy the skill folders by hand:

```bash
git clone https://github.com/Pratikvatsh/india-day-trader-skill
cp -r india-day-trader-skill/trader-* ~/.claude/skills/
```

On Windows PowerShell the second line is `Copy-Item -Recurse india-day-trader-skill\trader-* $HOME\.claude\skills\`.

Python 3.8 or newer, standard library only. No API keys and no paid data: prices come from Yahoo Finance's public chart endpoints, the stock lists from NSE.

## The skills

| skill | what it does | India edition |
|---|---|---|
| `/trader-scanner` | scans hundreds of charts for daily setups and opening-range breakouts | Nifty 50/100/200/500 lists from NSE, 9:15 IST range, new `--side short` for breakdowns |
| `/trader-news` | headlines for your watchlist, flags what moves a stock | India news feeds |
| `/trader-entry` | watches a setup bar by bar and says when the entry triggers | NSE bars, IST clock |
| `/trader-exit` | sets the stop and target before you enter | flat by 15:10, before broker MIS square-off |
| `/trader-timemachine` | replays thousands of sessions to show how a plan has played out | NSE sessions |
| `/trader-budget` | sizes the trade to your budget and max loss | rupees, India example config |
| `/trader-risk` | blocks trades over your limits | NSE tickers such as `M&M` and `BAJAJ-AUTO` |
| `/trader-broker` | prints the order ticket | you enter it yourself in Groww or any broker; Claude never sends it |
| `/trader-alerts` | rings when a price, stop or the opening bell hits | 9:15 IST bell, NSE holidays |
| `/trader-study` | **new.** backtests opening-range rules on the Nifty 500 and ranks today's signals | |
| `/trader-paper` | **new.** paper-trading journal: logs, settles from real bars, stats, circuit breaker | |
| `/trader-analyst` | reads company filings | US only (SEC EDGAR) |
| `/trader-pelosi` | US Congress stock disclosures | US only |

You don't need to type commands. Ask in plain words, for example "scan NSE for opening-range breakdowns", "backtest the opening range on the Nifty 500", "log this as a paper trade" or "how did my paper trades do this week".

## A trading day (IST)

1. Evening, after 15:35: `study.py fetch` adds the day's 5-minute bars to the cache, then `study.py run` picks a rule on older days and tests it on newer ones.
2. 9:00: read the study's report. Lead with its TEST line.
3. 9:15 to 9:45: the opening range forms (the study tests 5, 15 and 30 minutes).
4. From the first signal: `/trader-scanner`, then `/trader-entry`, `/trader-exit`, `/trader-timemachine`, `/trader-budget` and `/trader-risk`.
5. Then either `/trader-paper add` (paper) or `/trader-broker` for a ticket you enter yourself (real money).
6. 15:10: flat. After the close, `/trader-paper resolve` settles the paper trades.

## What the study found

Run on 14 December 2026 over the Nifty 500: 497 stocks, 62 sessions (10 September to 11 December 2026), 30,729 stock-days of 5-minute bars. Rules were picked on the first two thirds of the days and scored on the last third, which the pick never saw. Fills are pessimistic: if a bar touches both the stop and the target, it counts as the stop.

| rule (best of its kind, picked on train) | train avg R | test avg R |
|---|---|---|
| long breakout, 5, 15 or 30-minute range | -0.07 to -0.12 | -0.22 to -0.29 |
| buy the 9:15 open | -0.18 | -0.10 |
| short breakdown, 30-minute range, entries by 10:30, 0.5 % stop, hold to 15:10 | +0.25 | -0.10 (± 0.06) |
| same short rule, with zero costs | +0.50 | +0.15 (± 0.06) |
| same short rule, Groww charges at Rs 2,000 risk a trade | +0.32 | -0.03 (± 0.06) |

Costs are Groww's intraday charges plus 2 basis points of slippage a leg, for a trade sized to lose Rs 500 at the stop unless the row says otherwise. Of the 768 rules with enough trades, none made money on the test days after costs at Rs 500 risk. At Rs 2,000 risk, 22 did. With costs set to zero, 386 did.

The plain reading: in this sample the short breakdown had a small edge before costs, and Indian intraday charges (STT, brokerage, exchange fees, GST, stamp duty) plus slippage ate it. Bigger trades pay less in R because Groww's brokerage stops at Rs 20 an order, but STT and slippage grow with the trade, so at Rs 2,000 risk the rule is still only at break-even. Sixty-two sessions is a short sample, and stocks move together, so even the zero-cost result could be luck. The study prints this verdict on every run, so you see it before you trade.

## Safety

- The pack never places an order. `/trader-broker` in India mode prints a ticket for you to enter yourself.
- Paper trading is the default in both example configs. Short selling is off until you set `"allow_short": true`.
- `/trader-paper check` stops the day after your daily rupee loss, your trade count or a losing streak.
- This is education and tooling, not financial advice. The authors are not SEBI-registered investment advisers or research analysts. A SEBI study (July 2024) found that about 7 in 10 individual intraday traders in the equity cash segment lost money in FY 2022-23.
- Yahoo's data is unofficial and can be late or wrong. Check prices in your broker app before any real order.

## US mode (optional, kept from the original pack)

This pack is built for the NSE, and `/trader-study` and `/trader-paper` only work on Indian stocks. The original US behaviour is still there if you ever need it: set `TRADER_MARKET=US` for New York hours, NYSE holidays and dollars. `/trader-analyst` and `/trader-pelosi` come from the original pack and only cover US stocks.

## Tests

```bash
python -m unittest discover -s tests
```

All offline. The original suite pins US mode; `test_india.py`, `test_study.py` and `test_paper.py` cover India mode, the short-side scanner, the hand-entered ticket, the charges, the trade simulator and the journal.

## Credits

- The original eleven skills and their tests: Jake Schincariol, [day-trader-skill](https://github.com/Jakeschincariol/day-trader-skill), MIT.
- Indian statutory charge rates and broker pricing follow [Shubhamkumartrichy/claude-trading-skills-india](https://github.com/Shubhamkumartrichy/claude-trading-skills-india) (`trading-costs`, MIT), rates as of 31 October 2026.
- NSE trading holidays for 2026 from the exchange's published list.

## License

MIT. See [LICENSE](LICENSE).
