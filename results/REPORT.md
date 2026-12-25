# NIFTY SMA strategy: ATM option selling backtest

**Selling ATM options, the strategy made ₹23.4 lakh after costs on ₹32 lakh over four years, about 18% a year before compounding.** The profit is thin: it is not statistically reliable, and it almost disappears if each fill is half a point worse than assumed.

The test covers 14 November 2022 to 13 November 2026 (988 trading days) and uses real 1-minute NIFTY option prices. A close above the SMA sells the at-the-money put; a close below sells the at-the-money call. Each trade uses the nearest weekly expiry, including on expiry day.

## Baseline result

The baseline uses the +100/+90/10 trailing stop measured on the index, 15-minute checks, 1,300 units, ₹32 lakh and 0.5 points of slippage a side.

| Measure | Result |
| --- | --- |
| Trades | 1,580 (1.6 a day) |
| Gain before costs | 2.4 premium points a trade |
| Cost | 1.2 points a trade |
| Net profit | ₹23.4 lakh |
| Win rate and profit factor | 51% and 1.08 |
| Maximum drawdown | ₹14.7 lakh, 46% of capital |
| Worst day | -₹2.8 lakh |

In the charts, T1 is the +40/12 trailing stop, T2 is +45/12 and T3 is +100/+90/10.

![Equity](charts/01_equity.png)

![Yearly](charts/04_yearly.png)

## How strong the evidence is

- **For:** 35 of the 36 stop and cadence combinations made money. Trading the opposite of every signal lost ₹51.9 lakh, so the SMA direction helps and this is not only option decay.
- **For:** choosing the best combination each quarter from the previous 12 months made ₹16.9 lakh over three years, with 8 winning quarters out of 12.
- **Against:** resampling the baseline's own days gives about a 12% chance of making nothing over four years.
- **Against:** in the year before the test, November 2021 to November 2022, 35 of the 36 combinations lost money, by up to ₹9.9 lakh.

## The reported returns

Growth from ₹32 lakh to ₹2.5 crore could not be reproduced. It needs about 16,800 net points on 1,300 units. The best combination made 2,292 net points, or ₹29.8 lakh.

## Net profit by stop and cadence

All figures are ₹ lakh over four years. The points can be measured on the index or on the option premium, so both are shown.

| Cadence | T1 index | T2 index | T3 index | T1 premium | T2 premium | T3 premium |
| --- | --- | --- | --- | --- | --- | --- |
| Tick (approximated) | 0.4 | 8.3 | 14.3 | 25.1 | 22.3 | 18.8 |
| 1 minute | -5.6 | 4.5 | 12.9 | 25.2 | 19.6 | 13.8 |
| 5 minutes | 18.6 | 22.3 | 17.2 | 29.8 | 25.1 | 19.7 |
| 15 minutes | 27.7 | 26.3 | 23.4 | 15.7 | 17.0 | 23.2 |
| Trailing 15 minutes, other limits tick | 19.3 | 15.6 | 14.6 | 10.7 | 10.3 | 14.1 |
| Stop moves every 15 minutes, rests at the exchange | 18.4 | 11.2 | 15.2 | 24.5 | 21.9 | 16.8 |

- **Cadence:** 15-minute checks clearly beat tick checks only for T1 on the index. For T3 the difference is within noise.
- **Whipsaws:** for T3 on the index, 85% of trailing exits on tick checks were followed by a better price within an hour, against 57% on 15-minute checks.
- **Risk:** the 5% daily limit is ₹1.6 lakh. Tick checks held the worst day to that; 15-minute checks let it reach ₹2.8 lakh.
- **Trailing stop:** removing it gave ₹24.1 lakh, about the same as the baseline.

## What changes the answer

| Change from the baseline | Net, ₹ lakh |
| --- | --- |
| Slippage 0 points a side | 44.3 |
| Slippage 1 point a side | 2.7 |
| Slippage 2 points a side | -40.0 |
| Fill one minute later | 15.5 |
| No new trade after a stop | 20.3 |
| No risk rules at all | 22.0 |
| ₹50 lakh of capital behind the limits | 10.5 |
| SMA of 18 / 20 / 24 / 26 periods | -0.9 / 18.8 / 20.6 / 15.9 |
| Same signals traded as futures | -95.3 |

These show which assumptions matter. They are not settings to pick from.

## Limits of this test

- The option prices are a free public copy of broker data, not checked against NSE records. One of the 988 days had no usable prices.
- There are no bid and ask prices, so slippage is an assumption.
- Tick checks are rebuilt from 1-minute highs and lows.
- Margin is not modelled. Selling 20 lots may need more than ₹32 lakh; check this with your broker.
- Quantity is fixed at 1,300 and profits are not reinvested. Income tax is not included.

## Checks

- The run without risk rules was recomputed from the raw files with separate code: 3,709.45 points and 1,645 trades, an
  exact match.
- 36 automated tests, including one that changes future prices and confirms that no earlier trade moves.
- Option prices were compared with the index on every day: call minus put stays in line with index minus strike, and the
  at-the-money options lose their value on the correct weekly expiry day, Thursday until August 2025 and Tuesday since.

## Questions that decide the next version

1. Are the 40, 45 and 100 points measured on the index or on the option premium?
2. Do you sell the nearest weekly expiry every day, including on expiry day?
3. What slippage do your real fills show? A few contract notes would settle it.
4. After a stop, may the next SMA flip open a new trade that day?
5. Is ₹32 lakh the capital behind the 2% and 5% limits?

Every assumption is in the [requirements register](../docs/requirements_register.md).

## Other charts

These use trailing stops measured on the index.

![Drawdown](charts/02_drawdown.png)
![Monthly returns](charts/03_monthly_returns.png)
![Trade distribution](charts/05_trade_distribution.png)
![Profit factor](charts/06_profit_factor.png)
![Cadence](charts/07_cadence.png)
![Trailing](charts/08_trailing.png)
![Whipsaw](charts/09_whipsaw.png)
![Risk and return](charts/10_risk_return.png)
