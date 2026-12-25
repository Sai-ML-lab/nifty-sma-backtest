# NIFTY SMA backtest

Research platform for an intraday NIFTY option-selling strategy. At 10:15 it compares the last 30-minute candle with
its 22-period SMA and sells the at-the-money put (above) or call (below). It reverses when a candle closes across the
SMA and squares off at 15:15, with trade-loss, daily-loss and trailing-stop rules on configurable monitoring cadences.
**Research only. There is no live or paper trading code.**

- [Results](results/REPORT.md)
- [Final rules and all refinement research](results/research/RESEARCH.md): `config/final.yaml`, run by `research/final.py`
- [Requirements register](docs/requirements_register.md): open questions and the assumptions used meanwhile

## Run it

```bash
pip install -r requirements.txt
./scripts/fetch_data.sh          # about 1.1 GB: 1-minute NIFTY 50 index and option candles
python -m pytest
python run_all.py                # 108 runs, about a minute; rewrites results/
python scripts/check_tick_approximation.py
```

To change the strategy, edit `config/base.yaml`; to add an experiment, edit `config/experiments.yaml`. Each run is saved
in `results/runs/<name>-<config hash>/` with its full configuration, code version, data commit, metrics and trade log.
The trade logs are not committed, apart from `results/baseline_trades.csv`; `run_all.py` recreates them.

`results/REPORT.md` is written by hand from those files. Update it after a re-run that changes the numbers.

## Layout

| File | Does |
|---|---|
| `nifty_sma/data.py` | Load, validate, build 30-minute candles and SMA signals, look up option prices |
| `scripts/build_options.py` | Turn the raw option files into one file per day, by strike |
| `scripts/build_monthly_options.py` | The same for the real 2017 to 2020 prices, monthly expiries |
| `nifty_sma/risk.py` | Trade loss, daily loss and trailing stop, each independent |
| `nifty_sma/engine.py` | Order of events, entries, flips, exits, fills |
| `nifty_sma/checks.py` | Optional entry checks, used by the final rules only |
| `nifty_sma/costs.py` | Options and futures charges by date |
| `nifty_sma/metrics.py`, `whipsaw.py` | Performance and whipsaw analysis |
| `nifty_sma/experiments.py` | Experiment matrix, walk-forward, regimes, saved records |
| `nifty_sma/charts.py` | Report charts |

Experiment names: `T3-D` is trailing stop T3 on cadence D, with points measured on the option premium;
`T3-Di` measures them on the index, for comparison. `S-` is a sensitivity run, `P-` uses the other intrabar order,
`H-` covers November 2021 to November 2022.

Data: [index candles](https://github.com/technovusin/nifty50-historical-data) (MIT licence),
[option candles](https://github.com/Ved-Aghera-15/dhan-nifty-sensex-options-1min) (shared as-is, collected from DhanHQ),
[2017 to 2020 option candles](https://zenodo.org/records/10899828) by Aparna Bhat (CC0) and
[daily India VIX](https://github.com/Gaurav7888/Predicting_Market_Volatility). None is stored in this repository.
