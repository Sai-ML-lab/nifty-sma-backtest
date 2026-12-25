# Requirements register

"Assumed" means the backtest uses a placeholder that the strategy owner has **not** confirmed.
"Effect" is the 4-year net profit with the alternative. The baseline makes ₹23.2 lakh.

| ID | Open question | Status or assumption | Setting | Effect of the alternative |
|---|---|---|---|---|
| R1 | Exact instrument | **Confirmed 25 Dec 2026: selling ATM options, nearest weekly expiry, including expiry day.** Assumed: puts when bullish, calls when bearish | `position.instrument` | Futures: -₹95.3 lakh |
| R2 | Does "1300 Q" mean 1,300 units? | Assumed yes: exactly 20 lots of 65. Kept constant although the lot size was 50, 25 and 75 earlier | `position.quantity` | Scales everything |
| R3 | SMA on the underlying or the traded instrument? | Assumed underlying index | - | Not tested |
| R4 | Which candle and price at 10:15? | Assumed the 09:45-10:15 candle; fill at the open of the 10:15 minute | `strategy.entry_time` | One minute later: ₹18.6 lakh |
| R5 | T1/T2 activation at 40 or 45? | Both are run | `experiments.yaml` | ₹15.7 lakh and ₹17.0 lakh at cadence D |
| R6 | Points on the index or the option premium? | **Confirmed 25 Dec 2026: option premium** | `risk.trailing.basis` | Index: ₹23.4 lakh for T3. All combinations are also run on the index for comparison |
| R7 | Capital: margin, notional or allocated? | Assumed ₹32 lakh allocated | `position.capital` | ₹50 lakh: ₹17.1 lakh |
| R8 | New position on a flip after a trade stop? | Assumed yes, on a fresh SMA cross | `strategy.after_trade_stop` | No re-entry after either stop: ₹23.3 lakh |
| R9 | New position on a flip after a trailing stop? | Assumed yes, on a fresh SMA cross | `strategy.after_trailing_stop` | Tested together with R8 |
| R10 | Several rules at once | Assumed order: daily loss, trade loss, trailing stop, day end, SMA flip. A risk exit on a flip candle cancels that flip | `engine.py` | Not tested |
| R11 | Capital base for the 5% daily limit | Assumed the same ₹32 lakh | `position.capital` | See R7 |
| R12 | Does the 2% limit apply to each flipped position? | Assumed yes, separately to each position | - | Not tested |

## Contradictions and gaps found in the requirements

1. **The reported results do not agree with each other.** ₹32 lakh growing to ₹2.5 crore in 4 years is 67% a year
   compounded. 100% a year compounded would give ₹5.1 crore. Without compounding it is about ₹4.5 lakh a month, the
   top of the reported ₹2-5 lakh range.
2. **The limits are in rupees but the trailing stop is in points.** 2% of ₹32 lakh on 1,300 units is 49 premium points,
   and 5% is 123.
3. **T3 does not fit premium points.** A sold option can gain at most the premium received, 98 points on average, so a
   +100-point activation is rarely reached: 7 of 1,579 trades.
4. **"Every tick" cannot be tested for 4 years.** Only 1-minute candles are available for that period.
5. **Section 7 says 12 primary experiments; section 6 lists five cadence sets.** All 15 are run, plus a sixth set (F):
   the stop level moves every 15 minutes but rests at the exchange.

## Other modelling choices

- 30-minute candles start at 09:15. The last candle of the day is 15 minutes long, and it counts in the SMA. The SMA
  runs across days.
- The strike is the multiple of 50 nearest the index just before entry. It stays fixed until exit; a flip picks a new one.
- If the option did not trade in the exit minute, the last traded price is used (3 of 1,579 baseline trades). On
  28 June 2024 there are no usable at-the-money prices, so there is no trade.
- In the index comparison, a trailing stop checked on "tick", fills at the premium found at the matching point of that minute.
- Muhurat and other special sessions are left out of both trading and the SMA.
- Quantity and capital are fixed, and profits are not reinvested.
- Scheduled checks see only the last traded price. A trailing stop on a 15-minute cadence does not know about highs
  between checks.
- From 3 August 2026 the index usually stops moving at 15:15 because of the closing auction. The 15:15 exit is unaffected.
- Margin is not modelled. Selling 20 lots may need more than ₹32 lakh.
