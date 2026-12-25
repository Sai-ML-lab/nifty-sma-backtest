# NIFTY SMA strategy: ATM option selling backtest

**Selling ATM options, the strategy made ₹23.2 lakh after costs on ₹32 lakh over four years, about 18% a year before compounding.** The profit is thin: it is not statistically reliable, and it almost disappears if each fill is half a point worse than assumed.

The test covers 14 November 2022 to 13 November 2026 (988 trading days) and uses real 1-minute NIFTY option prices. A close above the SMA sells the at-the-money put; a close below sells the at-the-money call. As confirmed, each trade uses the nearest weekly expiry, including on expiry day, and trailing-stop points are measured on the option premium.

## Baseline result

The baseline uses the +100/+90/10 trailing stop, 15-minute checks, 1,300 units, ₹32 lakh and 0.5 points of slippage a side.

| Measure | Result |
| --- | --- |
| Trades | 1,579 (1.6 a day) |
| Gain before costs | 2.4 premium points a trade |
| Cost | 1.2 points a trade |
| Net profit | ₹23.2 lakh |
| Win rate and profit factor | 50% and 1.07 |
| Maximum drawdown | ₹16.2 lakh, 51% of capital |
| Worst day | -₹2.8 lakh |

In the charts, T1 is the +40/12 trailing stop, T2 is +45/12 and T3 is +100/+90/10.

![Equity](charts/01_equity.png)

![Yearly](charts/04_yearly.png)

## How strong the evidence is

- **For:** all 18 stop and cadence combinations made money. Trading the opposite of every signal lost ₹43.5 lakh, so the SMA direction helps and this is not only option decay.
- **Mixed:** choosing the best combination each quarter from the previous 12 months made ₹12.1 lakh over three years, but only 6 of 12 quarters won.
- **Against:** resampling the baseline's own days gives about a 13% chance of making nothing over four years.
- **Against:** in the year before the test, November 2021 to November 2022, 17 of the 18 combinations lost money, by up to ₹6.6 lakh.

## The reported returns

Growth from ₹32 lakh to ₹2.5 crore could not be reproduced. It needs about 16,800 net points on 1,300 units. The best combination made 2,292 net points, or ₹29.8 lakh.

## The +100/+90/10 stop almost never acts

It closed only 7 of 1,579 trades. A sold option can gain at most the premium received, which averaged 98 points, and 58% of trades started at 100 points or less. Removing the trailing stop completely gave ₹24.1 lakh, about the same. The +40/12 stop closed 167 trades and the +45/12 stop 125.

## Net profit by stop and cadence

All figures are ₹ lakh over four years.

| Cadence | T1: +40/12 | T2: +45/12 | T3: +100/+90/10 | Worst day |
| --- | --- | --- | --- | --- |
| Tick (approximated) | 25.1 | 22.3 | 18.8 | -1.6 |
| 1 minute | 25.2 | 19.6 | 13.8 | -2.7 |
| 5 minutes | 29.8 | 25.1 | 19.7 | -2.9 |
| 15 minutes | 15.7 | 17.0 | 23.2 | -2.8 |
| Trailing 15 minutes, other limits tick | 10.7 | 10.3 | 14.1 | -1.6 |
| Stop moves every 15 minutes, rests at the exchange | 24.5 | 21.9 | 16.8 | -1.6 |

- **Cadence:** no cadence reliably beats tick checks. The gaps between tick, 1, 5 and 15 minutes are all within noise.
- **Whipsaws:** for +40/12, 56% of trailing exits on tick checks were followed by a better price within an hour, against 23% on 15-minute checks. That did not turn into more profit.
- **Risk:** the 5% daily limit is ₹1.6 lakh. Tick checks held the worst day to that; slower checks let it reach ₹2.7 to ₹2.9 lakh.

## What changes the answer

| Change from the baseline | Net, ₹ lakh |
| --- | --- |
| Slippage 0 points a side | 44.1 |
| Slippage 1 point a side | 2.1 |
| Slippage 2 points a side | -38.7 |
| Fill one minute later | 18.6 |
| No new trade after a stop | 23.3 |
| No risk rules at all | 22.0 |
| ₹50 lakh of capital behind the limits | 17.1 |
| SMA of 18 / 20 / 24 / 26 periods | 1.8 / 20.9 / 25.2 / 21.0 |
| Trailing points measured on the index | 23.4 |
| Same signals traded as futures | -95.3 |

These show which assumptions matter. They are not settings to pick from.

## Limits of this test

- The [option prices](https://github.com/Ved-Aghera-15/dhan-nifty-sensex-options-1min) are a free public copy of broker data, not checked against NSE records. One of the 988 days had no usable prices.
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

## Questions still open

1. What slippage do your real fills show? A few contract notes would settle it.
2. After a stop, may the next SMA flip open a new trade that day?
3. Is ₹32 lakh the capital behind the 2% and 5% limits?

Every assumption is in the [requirements register](../docs/requirements_register.md).

## Other charts

![Drawdown](charts/02_drawdown.png)
![Monthly returns](charts/03_monthly_returns.png)
![Trade distribution](charts/05_trade_distribution.png)
![Profit factor](charts/06_profit_factor.png)
![Cadence](charts/07_cadence.png)
![Trailing](charts/08_trailing.png)
![Whipsaw](charts/09_whipsaw.png)
![Risk and return](charts/10_risk_return.png)
