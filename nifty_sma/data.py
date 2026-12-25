"""Load, validate and resample 1-minute index candles (Asia/Kolkata wall time)."""
from __future__ import annotations

import subprocess
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

SESSION_MINUTES = 375  # 09:15 to 15:29
STRIKE_STEP = 50
INDEX, CALL, PUT = "index", "call", "put"


def load_minutes(root: str | Path) -> pd.DataFrame:
    files = sorted(Path(root).glob("1min/*/*.csv"))
    if not files:
        raise FileNotFoundError(f"no 1-minute files under {root}; run scripts/fetch_data.sh")
    cols = ["Epoch", "Timestamp", "Open", "High", "Low", "Close"]
    df = pd.concat([pd.read_csv(f, usecols=cols) for f in files], ignore_index=True)
    df.columns = [c.lower() for c in df.columns]
    df["ts"] = pd.to_datetime(df.pop("timestamp"))
    return df.sort_values("ts", kind="stable", ignore_index=True)


def source_version(root: str | Path) -> str:
    r = subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"], capture_output=True, text=True)
    return r.stdout.strip() or "unknown"


def validate(df: pd.DataFrame) -> dict:
    """Report data problems. Raises on those that would corrupt a backtest."""
    dup = int(df.ts.duplicated().sum())
    ohlc = df[["open", "high", "low", "close"]]
    bad = int(((df.high < ohlc.max(axis=1)) | (df.low > ohlc.min(axis=1)) | (ohlc <= 0).any(axis=1)).sum())
    nulls = int(ohlc.isna().sum().sum())
    report = {"rows": len(df), "duplicates": dup, "bad_ohlc": bad, "nulls": nulls}
    if "epoch" in df:
        ist = pd.to_datetime(df.epoch, unit="s") + pd.Timedelta(minutes=330)
        report["timestamp_mismatch"] = int((ist != df.ts).sum())
    if any(v for k, v in report.items() if k != "rows"):
        raise ValueError(f"data failed validation: {report}")
    day = df.ts.dt.normalize()
    size = df.groupby(day).size()
    report["sessions"] = len(size)
    report["sessions_missing_1_to_5_minutes"] = int(((size < SESSION_MINUTES) & (size >= SESSION_MINUTES - 5)).sum())
    report["special_sessions"] = [f"{d:%Y-%m-%d} ({n} min)" for d, n in size[size < SESSION_MINUTES - 5].items()]
    return report


@dataclass
class OptionBook:
    """One day of 1-minute option candles for the nearest weekly expiry, by fixed strike."""

    strikes: np.ndarray
    prices: np.ndarray  # [call, put] x strike x minute x [open, high, low, close]
    _cache: dict = field(default_factory=dict, repr=False)

    def candles(self, kind: str, strike: float):
        """(open, high, low, close, traded) lists, or None if the strike is not in the file.

        In a minute with no candle all four prices are the last traded one and `traded` is False.
        """
        key = (kind, strike)
        if key not in self._cache:
            k = np.flatnonzero(self.strikes == strike)
            if not len(k):
                return None
            p = self.prices[0 if kind == CALL else 1, k[0]].astype(float).round(2)
            traded = np.isfinite(p[:, 3])
            last = np.maximum.accumulate(np.where(traded, np.arange(len(p)), -1))
            carried = np.where(last >= 0, p[last, 3], np.nan)
            p = np.where(traded[:, None], p, carried[:, None])
            self._cache[key] = (*(p[:, c].tolist() for c in range(4)), traded.tolist())
        return self._cache[key]


@dataclass
class Session:
    """One trading day. Index i is the minute that starts i minutes after 09:15."""

    date: pd.Timestamp
    open: list
    high: list
    low: list
    close: list
    signal: dict  # minute index of a decision -> +1 / -1 / 0, from candles completed by then
    prior_signal: int  # last non-zero signal known before the day's entry decision
    options: OptionBook | None = None
    refused: frozenset = frozenset()  # (minute, side) entries that fail the optional entry checks

    def candles(self, kind: str, strike: float | None):
        if kind == INDEX:
            return self.open, self.high, self.low, self.close, None
        return self.options.candles(kind, strike) if self.options else None


def candles(df: pd.DataFrame, minutes: int = 30) -> pd.DataFrame:
    """Aggregate to candles anchored at 09:15. `end` is when a candle is complete and usable."""
    day = df.ts.dt.normalize()
    offset = ((df.ts - day).dt.total_seconds() // 60).astype(int) - 555
    out = (
        df.assign(day=day, slot=offset // minutes)
        .groupby(["day", "slot"], as_index=False)
        .agg(open=("open", "first"), high=("high", "max"), low=("low", "min"), close=("close", "last"))
    )
    out["end"] = np.minimum((out.slot + 1) * minutes, SESSION_MINUTES)
    return out


def regular_days(df: pd.DataFrame) -> pd.DataFrame:
    """Drop special sessions (Muhurat, disaster-recovery drills): they have no 10:15-15:15 window."""
    day = df.ts.dt.normalize()
    return df[day.groupby(day).transform("size") >= SESSION_MINUTES - 5].reset_index(drop=True)


def build_sessions(df: pd.DataFrame, candle_minutes: int = 30, sma_period: int = 22,
                   entry_minute: int = 60, band: float = 0.0) -> list[Session]:
    """Turn minutes into sessions with signals. The SMA runs across days, as on a normal chart.

    With a band (% of price), the side changes only when a candle closes that far beyond the SMA.
    """
    df = regular_days(df)
    c = candles(df, candle_minutes)
    c["sma"] = c.close.rolling(sma_period).mean()
    # Compare with a small tolerance so floating-point noise is not read as a signal.
    diff = (c.close - c.sma).round(6)
    c["signal"] = np.sign(diff.where(diff.abs() > band / 100 * c.close, 0)).astype(int)
    if band:
        c["signal"] = c.signal.replace(0, np.nan).ffill().fillna(0).astype(int)
    c["valid"] = c.sma.notna()

    signals = {d: g for d, g in c.groupby("day")}
    known = c[["day", "end", "signal"]].copy()
    known["ff"] = known.signal.replace(0, np.nan).ffill().fillna(0).astype(int)
    before_entry = known[known.end < entry_minute].groupby("day").ff.last()

    sessions = []
    grid = pd.RangeIndex(SESSION_MINUTES)
    day = df.ts.dt.normalize()
    for d, g in df.groupby(day):
        s = signals[d]
        if not s.valid.all():
            continue  # SMA still warming up
        idx = ((g.ts - d).dt.total_seconds() // 60).astype(int).to_numpy() - 555
        m = g[["open", "high", "low", "close"]].set_axis(idx).reindex(grid)
        # A missing minute carries the last traded price: nothing was observable in it.
        close = m.close.ffill()
        for col in ("open", "high", "low"):
            m[col] = m[col].fillna(close)
        sessions.append(Session(
            date=d, open=m.open.tolist(), high=m.high.tolist(), low=m.low.tolist(), close=close.tolist(),
            signal=dict(zip(s.end.tolist(), s.signal.tolist())),
            prior_signal=int(before_entry.get(d, 0)),
        ))
    return sessions


def attach_options(sessions: list[Session], folder: str | Path) -> None:
    folder = Path(folder)
    if not any(folder.glob("*.npz")):
        raise FileNotFoundError(f"no option files in {folder}; run scripts/build_options.py")
    for s in sessions:
        path = folder / f"{s.date:%Y-%m-%d}.npz"
        if path.exists():
            with np.load(path) as z:
                s.options = OptionBook(z["strikes"], z["prices"])


def between(sessions: list[Session], start: str, end: str) -> list[Session]:
    a, b = pd.Timestamp(start), pd.Timestamp(end)
    return [s for s in sessions if a <= s.date <= b]
