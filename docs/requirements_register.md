# Requirements register

"Assumed" means the backtest uses a placeholder that the strategy owner has **not** confirmed.
"Effect" is the change in 4-year net profit against the baseline (-₹89.8 lakh), where it was tested.

| ID | Open question | Assumed for now | Setting | Effect of the alternative |
|---|---|---|---|---|
| R1 | Exact instrument | NIFTY futures, priced from the NIFTY 50 index | `data`, `costs` | Not tested. The most important question: costs and payoff differ completely for options |
| R2 | Does "1300 Q" mean 1,300 units? | Yes. 1,300 is exactly 20 lots at the current lot size of 65 | `position.quantity` | Scales everything |
| R3 | SMA on the underlying or the traded instrument? | Underlying index | - | Needs futures or options data |
| R4 | Which candle and price at 10:15? | The 09:45-10:15 candle; fill at the open of the 10:15 minute | `strategy.entry_time` | A 1-minute delay: -₹1.9 lakh |
| R5 | T1/T2 activation at 40 or 45? | Both are run | `experiments.yaml` | T1 and T2 are within ₹1.4 lakh at cadence D |
| R6 | Points on the underlying or the instrument? | Underlying index | `risk.trailing` | Needs options data |
| R7 | Capital: margin, notional or allocated? | ₹32 lakh allocated | `position.capital` | Notional (about ₹2.9 crore): +₹4.7 lakh, because the limits rarely trigger |
| R8 | New position on a flip after a trade stop? | Yes, on a fresh SMA cross | `strategy.after_trade_stop` | No re-entry after either stop: +₹36.8 lakh |
| R9 | New position on a flip after a trailing stop? | Yes, on a fresh SMA cross | `strategy.after_trailing_stop` | Tested together with R8 |
| R10 | Several rules at once | Daily loss, trade loss, trailing stop, day end, SMA flip. A risk exit on a flip candle cancels that flip | `engine.py` | Not tested |
| R11 | Capital base for the 5% daily limit | Same ₹32 lakh | `position.capital` | See R7 |
| R12 | Does the 2% limit apply to each flipped position? | Yes, separately to each position | - | Not tested |

## Contradictions and gaps found in the requirements

1. **The reported results do not agree with each other.** ₹32 lakh growing to ₹2.5 crore in 4 years is 67% a year
   compounded. 100% a year compounded would give ₹5.1 crore. Without compounding it is about ₹4.5 lakh a month, the
   top of the reported ₹2-5 lakh range.
2. **The trade limit usually acts before the trailing stop.** 2% of ₹32 lakh on 1,300 units is 49 points, and 5% is
   123 points. T3 needs a 100-point gain before it does anything.
3. **"Every tick" cannot be tested for 4 years.** Only 1-minute candles are available for that period.
4. **Section 7 says 12 primary experiments; section 6 lists five cadence sets.** All 15 are run, plus a sixth set (F):
   the stop level moves every 15 minutes but rests at the exchange.

## Other modelling choices

- 30-minute candles start at 09:15. The last candle of the day is 15 minutes long, and it counts in the SMA. The SMA
  runs across days.
- Muhurat and other special sessions are left out of both trading and the SMA.
- Quantity and capital are fixed. Profits are not reinvested, and trading continues on paper after capital runs out so
  that every period can be compared.
- Scheduled checks see only the last traded price. A trailing stop on a 15-minute cadence does not know about highs
  between checks.
- From 3 August 2026 the index usually stops moving at 15:15 because of the closing auction. The 15:15 exit is unaffected.
- Margin is not modelled. 1,300 units is a contract value above ₹3 crore, so check that ₹32 lakh covers the margin.
