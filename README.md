# India Day Trader skill for Claude

![India Day Trader: Claude skills for NSE intraday trading](docs/banner.svg)

![Market: NSE and BSE](https://img.shields.io/badge/market-NSE%20%7C%20BSE-ff9933)
![Universe: Nifty 500](https://img.shields.io/badge/universe-Nifty%20500-138808)
![Python 3.8+](https://img.shields.io/badge/python-3.8%2B-3776ab)
![No API keys](https://img.shields.io/badge/API%20keys-none-brightgreen)
[![tests](https://github.com/Pratikvatsh/india-day-trader-skill/actions/workflows/tests.yml/badge.svg)](https://github.com/Pratikvatsh/india-day-trader-skill/actions/workflows/tests.yml)
![License: MIT](https://img.shields.io/badge/license-MIT-blue)

13 Claude skills for intraday trading on NSE and BSE: scan the Nifty 500, time entries and exits in IST, backtest the rules on real 5-minute bars with real Indian charges, and paper trade before you risk a rupee.

> **Made for the Indian stock market and the NSE.** Everything works out of the box for Indian traders: NSE hours (9:15 to 15:30 IST), NSE trading holidays, NSE symbols (`RELIANCE`, `M&M`, `BAJAJ-AUTO`), Nifty 50/100/200/500 stock lists, India VIX, prices in rupees, Indian intraday charges (STT, stamp duty, GST, SEBI and exchange fees), Indian brokers (Groww, Zerodha, Upstox, Angel One, Dhan) and an exit before the broker's MIS auto square-off. BSE symbols work too (add `.BO`). You don't need to set anything to trade Indian stocks.

You talk to Claude in plain words. No commands to learn:

```
You:    Scan NSE for stocks breaking below their 30-minute range by 10:30.
Claude: 24 of 98 charts closed below their opening-range low by 10:30 AM:
           9:50 AM  ABDL        Rs 812.90  range 815.00 to 836.50  -0.26% under
           9:50 AM  ADANIPORTS  Rs 1,864.00  range 1,864.20 to 1,893.90  -0.01% under
           9:50 AM  BPCL        Rs 303.10  range 303.20 to 309.00  -0.03% under
           ...
```

The pack never places an order. It tells you what the rules say; you decide, and you enter any order yourself in your broker app.

## What makes it different

The other Indian trading skill packs I read mostly work on daily candles or answer from reference notes. This pack works on the trading day itself:

- **Live intraday scanning.** It reads 5-minute bars for the whole Nifty 500 and finds the stocks that just broke above, or below, their opening range.
- **A backtest across the whole market.** `trader-study` tests 778 opening-range rules across every stock in the Nifty 500 at once (30,729 stock-days), not one chart at a time.
- **Tested on days it never saw.** It picks the best rule on older days and grades it on newer ones. When a rule only worked in hindsight, the report says so.
- **Real Indian costs.** Groww, Zerodha, Upstox, Angel One and Dhan brokerage, plus STT, exchange and SEBI fees, stamp duty, GST and slippage, sized to your own rupee risk per trade.
- **A paper journal that settles itself.** Log a trade, and after the close it reads the real 5-minute bars and books the exit, the charges and the R multiple for you.
- **A circuit breaker.** It stops the day after your loss limit, your trade count or a losing streak.
- **Nothing to install or pay for.** Python 3.8+ standard library only. No API keys, no broker login, no paid data.

## How it compares

Here is how it stacks up against the other Indian trading skill packs on GitHub that I read in December 2026:

| | this pack | [claude-trading-skills-india](https://github.com/Shubhamkumartrichy/claude-trading-skills-india) | [vectorbt-backtesting-skills](https://github.com/marketcalls/vectorbt-backtesting-skills) | [dhanhq-skills](https://github.com/dhan-oss/dhanhq-skills) |
|---|---|---|---|---|
| focus | intraday, opening range | swing, F&O, tax, research (35 skills) | backtesting with VectorBT | Dhan broker API |
| price data | 5-minute bars, live and history | daily bars (CSV or yfinance) | via OpenAlgo | Dhan API |
| backtest | whole Nifty 500 at once, train/test split | one instrument, walk-forward, Monte Carlo | VectorBT, walk-forward template | a guide for backtesting on Dhan data |
| journal | paper journal that settles from real bars | CSV journal you fill in | none | log of real Dhan orders |
| places orders | never | with your yes, through the Kite or Groww MCP | no | yes, through Dhan |
| setup | Python 3.8+, nothing else | Python 3.10+, optional yfinance | OpenAlgo, VectorBT, TA-Lib | Dhan account and keys |

They work well together. For swing trades, F&O or tax, use claude-trading-skills-india. For trading the open on NSE, use this one.

## Install

You need Python 3.8 or newer and an internet connection for market data. The tools use the Python standard library only, so there is nothing to `pip install`. Every skill works in any agent that reads `SKILL.md` skills; pick yours below. Install all 13 together, because some skills call their neighbours (the paper journal uses the study, the study uses the scanner).

### Claude Code

```
/plugin marketplace add Pratikvatsh/india-day-trader-skill
/plugin install india-day-trader-skill@india-day-trader-skill
```

Or from a terminal: `claude plugin marketplace add Pratikvatsh/india-day-trader-skill`, then `claude plugin install india-day-trader-skill@india-day-trader-skill`. Restart Claude Code afterwards.

### Any agent, with the installer

Clone the repository once, then run `install.py` with the name of your agent:

```bash
git clone https://github.com/Pratikvatsh/india-day-trader-skill
cd india-day-trader-skill
python install.py claude        # Claude Code, without the plugin system: ~/.claude/skills
python install.py codex         # OpenAI Codex: $CODEX_HOME/skills (~/.codex/skills)
python install.py antigravity   # Google Antigravity: ~/.gemini/config/skills
python install.py agents        # agents that read the shared ~/.agents/skills folder
python install.py --dest PATH   # any other skills folder, for example a project's .agents/skills
python install.py --list        # what is installed where
```

On macOS and Linux use `python3` if `python` is not found. Running it again updates the skills in place; your own files (journal, study, config) live in the `trader/` folder of your project and are never touched. Start a new session in your agent afterwards so it loads the skills.

### OpenAI Codex, without cloning

Use the following prompt to install all 13 skills from GitHub. For India only, omit `trader-analyst` and `trader-pelosi`, which cover US filings and disclosures.

```
$skill-installer install trader-scanner trader-study trader-paper trader-entry trader-exit trader-risk trader-budget trader-broker trader-alerts trader-news trader-timemachine trader-analyst trader-pelosi from Pratikvatsh/india-day-trader-skill
```

### Google Antigravity, for one project

To use the skills in one workspace only, copy the `trader-*` folders into `.agents/skills/` at the root of that project (or run `python install.py --dest your-project/.agents/skills`).

### Claude.ai and the Claude desktop app (chat)

Download the `trader-*.zip` files from the [latest release](https://github.com/Pratikvatsh/india-day-trader-skill/releases/latest), or build them yourself:

```bash
python install.py claude-ai
```

That builds one zip per skill in `dist/`. Each zip swaps in a description under 200 characters, the stricter of the two limits in the Claude docs. Upload them in Customize > Skills > Add > Upload skill, with code execution turned on. One limit: the tools download prices from Yahoo Finance and NSE, and the claude.ai sandbox may not reach those sites, depending on your plan and network settings. If downloads fail there, use Claude Code, Codex or Antigravity on your own computer, where everything in this pack was tested.

### First run

Ask your agent: "download the Nifty 500 list and run the study". The first data download takes several minutes.

## The skills

| skill | what it does | India edition |
|---|---|---|
| `/trader-scanner` | scans hundreds of charts for daily setups and opening-range breakouts | Nifty 50/100/200/500 lists from NSE, 9:15 IST range, `--side short` for breakdowns |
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

Things you can ask: "scan NSE for opening-range breakdowns", "backtest the opening range on the Nifty 500", "should I buy at 9:15", "what stop loss worked best lately", "log this as a paper trade", "how did my paper trades do this week".

## A trading day (IST)

| time | what to do |
|---|---|
| evening, after 15:35 | `study.py fetch` saves the day's 5-minute bars, `study.py run` re-tests every rule |
| 9:00 | read the study's report, starting with its TEST line |
| 9:15 to 9:45 | the opening range forms (the study tests 5, 15 and 30 minutes) |
| from the first signal (9:50 for a 30-minute range) | `/trader-scanner`, then `/trader-entry`, `/trader-exit`, `/trader-timemachine`, `/trader-budget`, `/trader-risk` |
| entry | `/trader-paper add` for paper, or `/trader-broker` for a ticket you enter yourself |
| 15:10 | flat |
| after the close | `/trader-paper resolve` settles the paper trades |

## NSE holidays

The 2026 NSE holiday list is built in. NSE publishes the next year's list in a circular each December, and the 2027 list goes into the next release once it is out. Until then you can add it yourself: save the dates from the circular in your project folder as `trader/nse_holidays.json`, and every skill picks them up.

```json
{"holidays": {"2027-01-26": "Republic Day"}}
```

Put in the whole year from the circular. Any year with a date in the file counts as known, so a missing date would be treated as a trading day. On a date in a year the pack doesn't know, it tells you to check nseindia.com.

## The study: three months of NSE data

The numbers below come from the run on 14 December 2026. It covers **497 Nifty 500 stocks over 62 trading sessions (10 September to 11 December 2026), 30,729 stock-days of 5-minute bars**, with 778 rule variations tested. Yahoo serves the last 60 days of 5-minute bars; the study keeps every day it has downloaded, so the history grows each evening you run `fetch`.

Rules were picked on the first two thirds of the days and graded on the last third, which the pick never saw. Fills are pessimistic: if a bar touches both the stop and the target, it counts as the stop, and a gap through the stop fills at the open.

| rule (best of its kind, picked on train) | train avg R | test avg R |
|---|---|---|
| long breakout, 5, 15 or 30-minute range | -0.07 to -0.12 | -0.22 to -0.29 |
| buy the 9:15 open | -0.18 | -0.10 |
| short breakdown, 30-minute range, entries by 10:30, 0.5 % stop, hold to 15:10 | +0.25 | -0.10 (± 0.06) |
| same short rule, with zero costs | +0.50 | +0.15 (± 0.06) |
| same short rule, Groww charges at Rs 2,000 risk a trade | +0.32 | -0.03 (± 0.06) |

Costs are Groww's intraday charges plus 2 basis points of slippage a leg, for a trade sized to lose Rs 500 at the stop unless the row says otherwise. Of the 768 rules with enough trades, none made money on the test days after costs at Rs 500 risk. At Rs 2,000 risk, 22 did. With costs set to zero, 386 did.

What it found: in this sample the short breakdown after a 30-minute range had a real edge before costs (+0.15R a trade on unseen days, outside the noise band). Indian intraday charges and slippage took it away. Bigger trades pay less in R because Groww's brokerage stops at Rs 20 an order, but STT and slippage grow with the trade, so at Rs 2,000 risk the rule is only at break-even. Buying at 9:15 and long breakouts lost money in both halves. Sixty-two sessions is a short sample, and stocks move together, so treat all of this as a starting point. The full report is in [docs/study-report-2026-12-14.txt](docs/study-report-2026-12-14.txt).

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

All offline, and GitHub runs them on Linux, Windows and macOS (Python 3.8 to 3.12) on every push. The original suite pins US mode; `test_india.py`, `test_study.py` and `test_paper.py` cover India mode, the short-side scanner, the hand-entered ticket, the charges, the trade simulator and the journal. `test_install.py` checks the installer, the claude.ai zips and that every `SKILL.md` follows the shared skill format that Codex and Antigravity read.

## Contributing

Issues and pull requests are welcome, especially 2027 NSE holidays, more brokers' charges, and new intraday setups for the study to test. See [CONTRIBUTING](.github/CONTRIBUTING.md). Questions and paper-trading results go in [Discussions](https://github.com/Pratikvatsh/india-day-trader-skill/discussions). If the pack helps you, a star helps other Indian traders find it.

## Credits

This is the India edition of Jake Schincariol's [day-trader-skill](https://github.com/Jakeschincariol/day-trader-skill) (MIT). The original eleven skills and their tests are his work; India mode, the short-side scanner, `trader-study` and `trader-paper` are new here.

- Indian statutory charge rates and broker pricing follow [Shubhamkumartrichy/claude-trading-skills-india](https://github.com/Shubhamkumartrichy/claude-trading-skills-india) (`trading-costs`, MIT), rates as of 31 October 2026.
- NSE trading holidays for 2026 from the exchange's published list.

## License

MIT. See [LICENSE](LICENSE).
