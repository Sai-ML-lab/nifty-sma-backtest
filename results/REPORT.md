# First backtest: NIFTY 30-minute 22-SMA strategy

26 December 2022 to 24 December 2026, 986 trading days. Provisional: it prices the trade as **NIFTY futures using the
NIFTY 50 index**, because the traded instrument is not confirmed. See the
[requirements register](../docs/requirements_register.md) for every assumption.

## Result

**Traded as futures, the strategy loses money after costs in all 18 combinations tested.** The SMA signal shows a small
gain before costs, but each trade costs about twice what it earns.

| Baseline: T3, 15-minute checks, 1,300 units, ₹32 lakh | |
|---|---:|
| Trades | 1,480 (1.5 a day) |
| Before costs | +5,731 points, 5.8 a day |
| Average gain per trade before costs | 3.9 points |
| Average cost per trade | 8.5 points |
| Net result | -₹89.8 lakh |
| Win rate / profit factor | 38% / 0.85 |
| Maximum drawdown | ₹106 lakh |
| ₹32 lakh used up on | 31 December 2024 |

Losses beyond ₹32 lakh are on paper: the simulation keeps trading so that all periods can be compared.

![Equity](charts/01_equity.png)
![Yearly](charts/04_yearly.png)

## Answers to the eight research questions

1. **Does the strategy work?** Not as futures. The gain before costs is 5.8 points a day (t = 2.1), which is weak
   evidence. In 2017-2022 it was 1.3 points a day (t = 0.65), which cannot be told apart from zero.
2. **Can the reported returns be reproduced?** No. ₹2.18 crore on 1,300 units needs about 16,800 net points. The most
   any four-year run made, *before* costs, was 9,090.
3. **Which cadence is best?** None is reliably better. Slower checks cut whipsaws but did not raise profit by a
   statistically meaningful amount, and they made the worst day about three times larger.
4. **Which trailing stop is best?** T3 lost least at every cadence, but at 15 minutes its lead over T1 and T2 is within
   noise. Removing the trailing stop gave about the same result as T3 (-₹87.0 lakh).
5. **How much do whipsaws cost?** With T3 on 15-minute checks, 41% of trailing exits were followed by a new best price
   within an hour. Re-entering would have paid only 54% of the time, so most of that "missed profit" is hindsight. SMA
   whipsaws (two or more losing flips in a row in a day) cost ₹66.9 lakh over 183 trades.
6. **Maximum drawdown?** ₹106 lakh in the baseline, more than three times the capital.
7. **How sensitive is it to costs?** Completely. With no charges or slippage the baseline makes ₹77 lakh. Futures STT
   rose from 0.02% to 0.05% in April 2026, and the average cost is 15.6 points a trade since then, against 5.6 in 2023.
8. **Which configuration is most robust out of sample?** None. All 18 lose in both the training period (to June 2025)
   and the test period. Picking the best configuration each quarter lost ₹86.9 lakh, with 3 winning quarters of 12.

## Monitoring cadence (T3)

| Cadence | Net, ₹ lakh | Whipsaw rate, 60 min | Worst day, ₹ lakh | Overshoot past the limit, points |
|---|---:|---:|---:|---:|
| A: tick | -87.9 | 82% | -1.6 | 0.0 |
| B: 1 minute | -86.2 | 68% | -2.5 | 5.6 |
| C: 5 minutes | -80.0 | 52% | -3.4 | 11.4 |
| D: 15 minutes | -89.8 | 41% | -4.6 | 18.1 |
| E: trailing 15, rest tick | -82.8 | 42% | -1.6 | 4.3 |
| F: 15-minute stop level, resting order | -77.9 | 60% | -1.6 | 0.0 |

The 5% daily limit is ₹1.6 lakh. With 15-minute checks the worst day lost ₹4.6 lakh, or 14% of capital.

![Cadence](charts/07_cadence.png)
![Whipsaw](charts/09_whipsaw.png)

## Changing one assumption at a time

| Change from the baseline | Net, ₹ lakh |
|---|---:|
| Baseline | -89.8 |
| No new trade after a stop | -53.0 |
| No risk rules at all | -64.8 |
| No trailing stop | -87.0 |
| Limits measured on notional value | -85.0 |
| Fill one minute later | -91.7 |
| Slippage 0 / 2 / 3 points a side (baseline 1) | -52.3 / -129.4 / -162.0 |
| SMA 18 / 20 / 24 / 26 | -125.8 / -96.8 / -89.3 / -94.4 |
| No charges and no slippage | +77.0 |

These explain which open questions matter. They are not a menu to optimise from.

## How far to trust this

- The signal and trade count without risk rules were recomputed with separate code: 9,089.7 points and 1,641 trades, an
  exact match. There are 26 automated tests, including one that changes future prices and checks nothing earlier moves.
- "Tick" is rebuilt from 1-minute highs and lows. The assumed order inside a minute matters for T1 and T2: T1-A is 4.6
  points a day one way and 0.6 the other. On the 75 days with 15-second data, the order used here was the closer one.
- Index prices stand in for futures prices. The gap between them, margin and margin calls are not modelled.
- Taxes on profit are not included.

## Other charts

![Drawdown](charts/02_drawdown.png)
![Monthly returns](charts/03_monthly_returns.png)
![Trade distribution](charts/05_trade_distribution.png)
![Profit factor](charts/06_profit_factor.png)
![Trailing](charts/08_trailing.png)
![Risk and return](charts/10_risk_return.png)
