"""Turn the 2017 to 2020 NIFTY option files of Aparna Bhat (Zenodo 10899828, CC0) into one file per day, by strike.

The source has monthly expiries only, and each day uses the nearest one. Until weekly NIFTY options began in February
2019, that was the nearest expiry there was. After that, the strategy would have sold a weekly option instead, except in
the last week before a monthly expiry. January 2018 is missing from the source, so its days are left out.

Output data/processed/options_monthly/<date>.npz
"""
import io
import re
import sys
import zipfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "data/raw/bhat-2017-2020/options.zip"
OUT = ROOT / "data/processed/options_monthly"
NAME = re.compile(r"^(?:(CE|PE) ?(\d+)|NIFTY(?:\d\d[A-Z]{3}\d\d)?(\d+)(CE|PE))$")
MISSING = pd.date_range("2017-12-29", "2018-01-25")
MINUTES = 375
COLUMNS = ["name", "day", "time", "open", "high", "low", "close", "volume"]


def files(blob: bytes):
    """Every file in a zip, also inside the zips it holds. The TXT archives repeat the CSV ones, so they are skipped."""
    z = zipfile.ZipFile(io.BytesIO(blob))
    csv = any("CSV" in n.upper() for n in z.namelist())
    for i in z.infolist():
        if i.filename.lower().endswith(".zip"):
            if not (csv and "TXT" in i.filename.upper()):
                yield from files(z.read(i))
        elif not i.is_dir():
            yield Path(i.filename).stem.strip().upper(), z.read(i)


def read_month(job: tuple[str, str]) -> pd.DataFrame:
    year, month = job
    outer = zipfile.ZipFile(io.BytesIO(zipfile.ZipFile(SRC).read(year)))
    out = []
    for name, blob in files(outer.read(month)):
        m = NAME.match(name)
        if not m:
            raise ValueError(f"unexpected file name {name} in {month}")
        d = pd.read_csv(io.BytesIO(blob), header=None, usecols=range(8), names=COLUMNS)
        minute = d.time.str[:2].astype(int) * 60 + d.time.str[3:5].astype(int) - 555
        price = d[["open", "high", "low", "close"]].astype("float32")
        ok = minute.between(0, MINUTES - 1) & (d.volume > 0) & (price > 0).all(axis=1)
        ok &= (price.high >= price.max(axis=1)) & (price.low <= price.min(axis=1))
        out.append(price.assign(day=pd.to_datetime(d.day, format="%Y/%m/%d"), minute=minute.astype("int16"),
                                put=np.int8((m[1] or m[4]) == "PE"), strike=np.int32(m[2] or m[3]))[ok])
    df = pd.concat(out, ignore_index=True)
    return df.assign(expiry=df.day.max())


def main() -> None:
    if not SRC.exists():
        sys.exit(f"{SRC} is missing; run scripts/fetch_data.sh")
    source = zipfile.ZipFile(SRC)
    jobs = [(y, m) for y in source.namelist() if y.endswith(".zip")
            for m in zipfile.ZipFile(io.BytesIO(source.read(y))).namelist() if m.endswith(".zip")]
    with ProcessPoolExecutor(4) as pool:
        df = pd.concat(pool.map(read_month, jobs), ignore_index=True)
    df = df[~df.day.isin(MISSING)]
    df = df[df.expiry == df.groupby("day").expiry.transform("min")]
    OUT.mkdir(parents=True, exist_ok=True)
    for day, d in df.groupby("day"):
        middle = d.groupby(["put", "strike"]).close.median().unstack("put").dropna()
        atm = (middle[0] - middle[1]).abs().idxmin()
        d = d[(d.strike - atm).abs() <= 1500]
        strikes = np.sort(d.strike.unique())
        prices = np.full((2, len(strikes), MINUTES, 4), np.nan, dtype=np.float32)
        prices[d.put, np.searchsorted(strikes, d.strike), d.minute] = d[["open", "high", "low", "close"]].to_numpy()
        np.savez_compressed(OUT / f"{day:%Y-%m-%d}.npz", strikes=strikes.astype(float), prices=prices)
    print(df.day.nunique(), "days,", df.day.min().date(), "to", df.day.max().date())


if __name__ == "__main__":
    main()
