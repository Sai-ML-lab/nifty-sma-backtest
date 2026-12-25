# NIFTY SMA backtest

Research platform for an intraday NIFTY strategy: enter at 10:15 on the side of the 22-period SMA of 30-minute candles,
reverse when a candle closes across it, square off at 15:15, with trade-loss, daily-loss and trailing-stop rules on
configurable monitoring cadences. **Research only. There is no live or paper trading code.**

- [First results](results/REPORT.md)
- [Requirements register](docs/requirements_register.md): open questions and the assumptions used meanwhile

## Run it

```bash
pip install -r requirements.txt
./scripts/fetch_data.sh          # about 60 MB of public 1-minute NIFTY 50 candles
python -m pytest
python run_all.py                # 60 runs, under a minute; rewrites results/
python scripts/check_tick_approximation.py
```

To change the strategy, edit `config/base.yaml`; to add an experiment, edit `config/experiments.yaml`. Each run is saved
in `results/runs/<name>-<config hash>/` with its full configuration, code version, data commit, metrics and trade log.
The trade logs are not committed, apart from `results/baseline_trades.csv`; `run_all.py` recreates them.

`results/REPORT.md` is written by hand from those files. Update it after a re-run that changes the numbers.

## Layout

| File | Does |
|---|---|
| `nifty_sma/data.py` | Load, validate, build 30-minute candles and SMA signals |
| `nifty_sma/risk.py` | Trade loss, daily loss and trailing stop, each independent |
| `nifty_sma/engine.py` | Order of events, entries, flips, exits, fills |
| `nifty_sma/costs.py` | Futures charges by date |
| `nifty_sma/metrics.py`, `whipsaw.py` | Performance and whipsaw analysis |
| `nifty_sma/experiments.py` | Experiment matrix, walk-forward, regimes, saved records |
| `nifty_sma/charts.py` | Report charts |

Experiment names: `T3-D` is trailing stop T3 on cadence D. `S-` is a sensitivity run, `P-` uses the other intrabar order,
`H-` covers April 2017 to December 2022.

Data: [technovusin/nifty50-historical-data](https://github.com/technovusin/nifty50-historical-data), MIT licence.
