# Refinement research

**The final rules made ₹52.6 lakh after costs in four years, with 52% winning trades and a worst fall of ₹4.6 lakh. Plan
on far less: about ₹5 to 10 lakh a year on 1,300 units, and only if real slippage stays near 0.5 points a side.**
Written by hand from the files in this folder.

Period: 14 Nov 2022 to 13 Nov 2026, ₹32 lakh, 1,300 units, 0.5 points of slippage a side, unless stated.
All money is ₹ lakh after costs.

## Final review (25 Dec 2026)

### The final rules

`config/final.yaml`, run by `research/final.py` in the main engine:

- 30-minute candle against the 22 SMA. **The side changes only when a candle closes 0.05% beyond the SMA** (new).
- Take a trade only if at least **3 of 4 entry checks** hold (see "Fewer stop-outs" below).
- **Trailing stop: at +30 lock +10, then trail 20 points behind the best gain** (was +40/28/12).
- 1% trade loss, 5% daily loss, first entry 10:15, square-off 15:15, next SMA flip after a stop (unchanged).

| Case | Net | Worst fall | Win rate |
|---|---|---|---|
| **Final rules** | **52.6** | **4.6** | **52%** |
| Slippage 0 / 1.0 / 1.5 points a side | 65.9 / 37.0 / 17.5 | 3.6 / 5.8 / 7.6 | 52% / 51% / 49% |
| Every fill one minute late | 37.7 | 5.5 | 51% |
| Other assumed price path inside a minute | 48.8 | 5.5 | 52% |
| Refined version, for comparison | 38.0 | 10.1 | 45% |

By year from November 2021: 6.6, 8.2, 17.9, 12.2, 14.3. 36 of 49 months made money.

### Tests on days the rules were not chosen on

| Test | Net | Trades | Win rate |
|---|---|---|---|
| 14 days published later, 16 Nov to 4 Dec 2026, real prices | +3.1 | 18 | 56% |
| May 2017 to Nov 2021 (4.5 years), estimated prices, in today's points | +26.5, about 5.9 a year | 1,452 | 49% |
| The same at the prices of the time | +22.8, about 5.1 a year | 1,452 | 50% |
| The same in today's points, 1 point of slippage | +8.0 | 1,452 | 47% |

The older option prices are estimated from the index and India VIX (`research/older_data.py`), because real ones are not in
this project. On the 343 days where both exist, the final rules made 15.7 on estimated and 12.7 on real prices, so the
estimate is somewhat generous. An error of 1 point a trade would change the older result by about 19.

### 5-minute candles

They do not help. What matters is how far back the average looks, about 11 hours or more, not the candle size.

| Final rules on | Trades | Net | Net at 1 point slippage | 2017-2021, estimated |
|---|---|---|---|---|
| **30-minute, 22 SMA** | 1,238 | **52.6** | **37.0** | 26.5 |
| 5-minute, 22 SMA | 3,021 | 16.3 | -25.3 | 32.6 |
| 5-minute, 132 SMA (the same 11 hours) | 1,503 | 44.7 | 24.5 | 23.0 |
| 15-minute, 44 SMA (the same 11 hours) | 1,321 | 45.5 | 28.7 | 45.2 |
| 30-minute, 33 SMA | 1,143 | 49.7 | 36.4 | 33.4 |
| 60-minute, 22 SMA | 1,036 | 45.3 | 32.5 | 26.9 |

The 5-minute 22 SMA trades 2.4 times as often, so it loses 25.3 at 1 point of slippage (and 15.4 in 2017-2021). As a
helper it does not add anything either: entering only when it agrees with the 30-minute side gives less in 2022-2026, and
leaving when it turns loses money (next table).

### One change at a time

A single run depends on luck, for example on starting at 10:15 rather than 10:20. So each row is the average of 54 nearby
versions: six candle and SMA pairs that look back about 11 hours, and nine start times from 10:05 to 10:45.

| Change to the final rules | 2022-2026 | 2017-2021, estimated | Win rate |
|---|---|---|---|
| **Final rules** | **38.5** | **30.8** | **50%** |
| Refined version (before this review) | 25.7 | 18.9 | 42% |
| No band | 33.3 | 23.5 | 46% |
| No entry checks | 38.5 (worst fall 6.0, not 5.2) | 24.7 | 49% |
| Trail +40/28/12 | 33.3 | 36.2 | 47% |
| Trail +30/5/25 | 38.1 | 39.9 | 50% |
| Trail +40/15/25 | 37.9 | 50.1 | 47% |
| No trailing stop | 32.4 | 61.9 | 44% |
| Trade stop 0.75% / 1.25% / 2% | 34.4 / 34.2 / 26.9 | 21.3 / 32.8 / 42.0 | 45% / 53% / 57% |
| Trail +20/10/10 | 24.9 | 11.2 | 57% |
| Profit target of 20 points | 16.9 | 8.3 | 56% |
| One strike out of / in the money | 22.0 / 41.4 | 34.7 / 26.9 | 52% / 49% |
| No trade after a stop | 32.4 | 26.7 | 50% |
| Same side again 30 minutes after a stop | 40.7 (19.4 at 1 point, not 21.8) | 29.0 | 49% |
| At most 2 trades a day | 34.2 | 29.5 | 50% |
| Last entry 13:15 / square off 14:30 | 35.4 / 35.9 | 26.5 / 19.9 | 50% / 52% |
| Enter only if the 5-minute 22 SMA agrees | 30.9 | 31.1 | 50% |
| Leave when the 5-minute 22 SMA turns | -29.6 | -36.1 | 39% |
| Limit order 0.5 better for 5 minutes, then market | 36.6 (27.0 at 1 point, not 21.8) | 30.0 | 50% |

- **Every way of winning clearly more often earned less.** The best balance is about 50 to 53% wins.
- Wider trails look better on the estimated prices, but those prices flatter trades that are held longer: with the
  +100/90/10 stop the estimate was too high by 8 over the 343 days where real prices exist, against 3 for the final rules.
  On real prices the trails from +30/10/20 to +40/15/25 are equal.
- Limit orders pay only if a market order really slips by about 1 point. The test fills them only when the price trades
  0.5 beyond the limit, which is a guess.

### How much is luck

12,000 random rule sets (`python research/wide_tests.py random`, `wide_luck.json`, `wide_random_effects.csv`):

- 88% made money over the four years at 0.5 points of slippage, but only 51% at 1 point.
- The 100 best on Nov 2021 to Nov 2024 averaged 38.4 there and 6.8 in the two years after, or 3.4 a year. Choosing again
  every quarter on past results made 13 to 25 over the four years. That is what choosing by past profit is worth here.
- A bootstrap (White's reality check) puts the chance that none of them has any edge at 1% with 0.5 points of slippage
  and at 20% with 1 point. **Real slippage decides whether there is an edge.**
- The same settings do well in both periods: a look-back of 11 hours or more, a small band, 3 of 4 checks, a trailing
  distance of 20 points or more, a trade stop near 1%. The 100 best on real prices made 36.7 on the estimated
  2017-2021 prices, against 22.7 for the average rule set. The final rules sit in the middle of these ranges.
- The entry checks added 8.2 when they were first tested on one version. Averaged over nearby versions they add nothing in
  2022-2026 except a smaller worst fall. They add about 6 in 2017-2021, so they stay.

### Size and a hedge

| Final rules | Net | Worst fall | Net at 1 point slippage |
|---|---|---|---|
| 1,300 units | 52.6 | 4.6 | 37.0 |
| 1,300 units, option 500 points away bought as a hedge | 44.2 | 5.1 | 28.4 |
| 1,950 units with the hedge | 63.0 | 8.0 | 39.7 |
| 2,600 units with the hedge | 86.5 | 10.4 | 54.2 |

- The hedge costs about 2 a year and does not make ordinary bad days smaller. It is for the day that is not in this data:
  if trading halts after a 10% fall, a sold put on 1,300 units could lose about ₹30 lakh, nearly the whole account. With
  the hedge the loss stops at about ₹5 to 6 lakh.
- **Without a hedge, 1,300 units (20 lots) do not fit ₹32 lakh on expiry day.** They need about ₹32 to 38 lakh of margin on
  a normal day and ₹40 to 46 lakh on expiry day
  ([₹1.6 to 1.9 and ₹2.0 to 2.3 lakh a lot](https://aliceblueonline.com/blog/fo-margin-requirements-india-2026)). Expiry
  days made 16.1 of the 52.6, so skipping them is not a cheap way out. Hedging only on those days gives 49.3.
- With the hedge a lot should need roughly ₹0.6 lakh, or ₹0.95 lakh on expiry day. That is an estimate from the capped
  loss plus the exchange's 2% (4% on expiry day) of contract value; the broker's calculator has the real figure. On that
  estimate 1,950 units need up to ₹28 lakh and fit the account. 2,600 units need up to ₹38 lakh and do not.

### What is still worth doing

1. Measure real slippage. Each 0.1 point a side is worth about 3 over four years.
2. Freeze these rules and paper trade them for 2 to 3 months, without further tuning.
3. Test the frozen rules once on real 2017-2020 option prices
   ([Bhat, Zenodo 10899828](https://zenodo.org/records/10899828), monthly expiries).
4. Settle the hedge and check its margin with the broker before trading real money.

More tuning on the same five years is not on the list: it now mostly adds luck.

# Earlier stages

The sections below are as they stood before the final review. No indicator was added in them, except in the entry checks
section; elsewhere only the strategy's own settings were varied.

## Results

| Approach | Net | Worst fall | Chosen without seeing the test days? |
|---|---|---|---|
| Needed for ₹2.5 crore | 218 | | |
| Best of 1,620 combinations | 41.8 | 6.7 | No |
| Refined candidate (below) | 38.0 | 10.1 | No |
| Daily configuration picker (contextual bandit), 3 versions | 24.1 to 27.2 | 9.3 to 13.9 | Yes, within each version |
| Best combination so far, re-chosen every quarter | 23.4 | 9.6 | Yes |
| Baseline | 23.2 | 16.2 | Fixed rules |
| RL agent, free to sell either side every 15 minutes | 19.6 | 11.2 | Yes |
| Original rule in the RL simulator | 16.4 | 14.1 | Fixed rules |
| RL agent, SMA side or no trade | 16.2 | 8.3 | Yes |
| Average of the 50 best so far, re-chosen every quarter | 9.0 | 11.1 | Yes |

The RL rows compare with "Original rule in the RL simulator", not with the baseline: the simulator decides every 15
minutes and has no trailing stop.

## Refined candidate

`config/refined.yaml`: 30-minute candles and the 22 SMA as before, with a +40/lock 28/trail 12 stop on the premium,
a **1%** trade loss instead of 2%, and stops that can trigger at any time instead of every 15 minutes.

| Case | Net | Worst fall |
|---|---|---|
| As above | 38.0 | 10.1 |
| Slippage 0 / 0.25 / 1.0 / 1.5 points a side | 55.5 / 46.7 / 17.7 / -5.3 | 8.7 / 9.4 / 11.8 / 14.1 |
| Other assumed price path inside a minute | 34.2 | 10.5 |
| Every fill one minute late | 22.0 | 9.3 |
| No slippage and no charges | 60.4 | 8.2 |
| Year before the test (Nov 2021 to Nov 2022) | 1.5 | |

With tick checks, the 1% limit beat the 2% limit in 94% of like-for-like pairs over the four years. In the year before
it was also better on 30-minute candles, but not on 60-minute ones. That consistency is why it is worth testing further. It was still chosen after seeing
these results, so 38 is an optimistic figure. The gain over the 2% limit alone is not statistically reliable (t = 1.3).

## Fewer stop-outs: entry checks

600 of the refined version's 1,645 trades hit the 1% stop and lost 198. The stop itself is worth keeping: without it,
only 24% of those trades would have ended in profit, and together they would have lost slightly more.

**Candidate rule: take a trade only if it passes at least 3 of 4 checks when it opens.** The limits skip the weakest 20%
of trades on Nov 2021 to Nov 2024 (tuning years).

1. Today's range so far is at least 0.42 of the ATM straddle: the market is already moving.
2. The trade is not against the day: the move since the open is no worse than -0.16% in its direction.
3. ADX(14) on 30-minute candles is 33.8 or less: the trend is not already stretched.
4. Price is at least 0.05% away from the SMA: the cross is not marginal.

| 14 Nov 2022 to 13 Nov 2026 | All trades | 3 of 4 checks |
|---|---|---|
| Net | 38.0 | 46.2 |
| Net at 1 point of slippage | 17.7 | 29.3 |
| Worst fall | 10.1 | 8.5 |
| Win rate | 45% | 47% |
| Trades / stopped out | 1,645 / 600 | 1,348 / 485 |
| Last two years only (not used for the limits) | 20.8 | 26.7 |

How far to trust it:

- **The size is probably lucky.** Of 81 rules with nearby limits, 64% beat no filter in the last two years, with a median
  of 22.3 against 20.8. The chosen limits gave the best result of all 81. "3 of 4" was also picked from a few ways to
  combine the checks after seeing those years.
- **The direction has outside support.** On May 2017 to Nov 2021, with estimated option prices in today's points, the
  checks raise the refined version from 24.8 to 29.0 (`older_data.csv`).
- Of 77 single filters, 10 beat no filter in the tuning years and only 1 of them also did in the last two.
- Two learned filters, trained on earlier quarters only, did not help over four years (34.7 and 37.0 against 38.0).
- Stops set as a share of the premium (20% to 75%) did not beat the fixed 1% in the tuning years.

Files: `research/filters.py`, `filters.csv`, `premium_stops.csv`, `entry_checks.csv`. The learned filters were a one-off
check and are not in the code.

### Entry checks with a later start

Same limits, not re-tuned. Four years, ₹ lakh, from `research/start_times.py` and `start_times.csv`.

| First entry | Checks | Net | Net at 1 point slippage | Worst fall | Win rate |
|---|---|---|---|---|---|
| 10:15 | none | 38.0 | 17.7 | 10.1 | 45% |
| **10:15** | **3 of 4** | **46.2** | **29.3** | **8.5** | **47%** |
| 10:45 | none | 36.8 | 16.3 | 5.5 | 46% |
| 10:45 | 3 of 4 | 38.3 | 21.0 | 4.7 | 47% |
| 09:45 | 3 of 4 | 32.7 | 16.5 | 5.4 | 45% |
| 11:15 | 3 of 4 | 26.9 | 8.1 | 5.2 | 47% |

The two changes overlap rather than add up. The checks help at 09:45, 10:15 and 10:45, but not at 11:15.

## Why better selection does not get further

- Ranking the 1,620 combinations on the first three years says nothing about their rank in the last year (rank
  correlation -0.04).
- In 48% of splits of the period into halves, the best combination in one half was below the middle in the other. 50%
  is what pure luck gives.
- The median combination made 3.7, and 38% lost money.
- The RL agent made 8.7 points a day on the days it learned from and 1.5 on new days. The gap is memorised noise.
- Perfect hindsight, picking the best of 54 variants every day, gives 267. Reaching 218 would need about 80% of
  what perfect foresight earns.

## Position size and ₹2.5 crore

Refined candidate, including the ₹32 lakh start:

| Quantity | Fixed size: end | Worst fall | Compounded: end | Worst fall from peak |
|---|---|---|---|---|
| 1,300 | 70 | 10 | 95 | 28% |
| 2,600 | 108 | 20 | 235 | 49% |
| 3,900 | 146 | 30 | 480 | 64% |
| 7,400 | 248 | 58 | 1,268 | 88% |
| 2,600, slippage 1.0 | 68 | 24 | 66 | 54% |

"Compounded" scales quantity with the account, starting from the quantity shown. So about ₹2.4 crore does appear in one
case: double size, compounded, with rules picked in hindsight and 0.5 points of slippage. At 1 point the same case ends
at ₹66 lakh.

That case also does not fit the account. A naked NIFTY lot needs roughly ₹1.6 to 1.9 lakh of margin
([Alice Blue, April 2026 estimate](https://aliceblueonline.com/blog/fo-margin-requirements-india-2026)), and more on
expiry day. 1,300 units (20 lots) then need ₹32 to 38 lakh, which already uses the whole ₹32 lakh.

## Method

- `research/grid_search.py`: candle 15/30/60, SMA 14/18/22/26/34, five trailing stops and none, checks at tick/5/15
  minutes, trade loss 1/2/4%, re-entry after a stop or not.
- `research/analyse.py`: quarterly selection on earlier days only; overfitting check over 252 half-and-half splits; daily
  picker by ridge regression on days to expiry, gap from the SMA, time on that side and premium level.
- `research/rl_agent.py`: fitted Q-iteration with gradient-boosted trees, retrained every quarter on earlier days. The
  last year was held back until the design was fixed: the free agent made 10.5 there against 6.5 for the original rule,
  and 9.1 against 9.9 before it. Neither gap is statistically reliable.
- `research/refined.py`: stress cases and position size.
- `research/fast.py`: a compiled copy of the engine for wide searches. It matches the engine trade by trade on seven
  settings and is only used to search; the final rules' figures come from the engine itself (`research/final.py`).
- `research/wide_tests.py`: candles, one change at a time, and random rule sets. `research/older_data.py`: 2017 to 2021.

## Reproduce

```bash
python research/grid_search.py
python research/analyse.py
python research/refined.py
python research/filters.py
python research/final.py
python research/older_data.py
python research/wide_tests.py candles
python research/wide_tests.py changes
python research/wide_tests.py random               # about 6 minutes
python research/start_times.py
python research/rl_agent.py 1000 4000              # design period only
python research/rl_agent.py 4000 --final
python research/rl_agent.py 4000 --side-only --final
```
