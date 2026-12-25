# Refinement and reinforcement learning

**Tighter risk rules look like a real improvement. Reinforcement learning is not, and nothing tested comes near
₹2.5 crore on 1,300 units.** Written by hand from the files in this folder.

Period: 14 Nov 2022 to 13 Nov 2026, ₹32 lakh, 1,300 units, 0.5 points of slippage a side, unless stated.
All money is ₹ lakh after costs. No indicator was added; only the strategy's own settings were varied.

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

## Reproduce

```bash
python research/grid_search.py
python research/analyse.py
python research/refined.py
python research/rl_agent.py 1000 4000              # design period only
python research/rl_agent.py 4000 --final
python research/rl_agent.py 4000 --side-only --final
```
