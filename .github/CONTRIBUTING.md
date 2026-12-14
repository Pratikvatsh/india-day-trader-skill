# Contributing

Thanks for helping. Issues and pull requests are welcome, especially:

- NSE trading holidays for 2027 and later, from the official NSE circular (next to `NSE_HOLIDAYS_2026` in each script's India block; users can also drop them in `trader/nse_holidays.json`)
- charges for more Indian brokers (`BROKERS` in `trader-study/study.py`)
- new intraday setups for `trader-study` to test
- fixes for anything that reads NSE data wrongly

## Ground rules

- Standard library only, Python 3.8 or newer. No new dependencies.
- No tool may place, modify or cancel a real order. The user enters orders by hand.
- Keep backtests honest: pick on train days, report on test days, charge real costs,
  and settle a bar that touches both stop and target as the stop.
- Add a test for every change. Tests must run offline:

  ```bash
  python -m unittest discover -s tests
  ```

- No em-dashes in docs (a test checks), and no personal email addresses or local paths.

## Credit

The original eleven skills are Jake Schincariol's
[day-trader-skill](https://github.com/Jakeschincariol/day-trader-skill) (MIT).
Fixes that also apply to the US version are worth sending upstream too.
