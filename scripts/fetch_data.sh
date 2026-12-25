#!/usr/bin/env bash
# Download the public price data this project uses (about 1.1 GB) and prepare the option files.
#  - 1-minute NIFTY 50 index candles: technovusin/nifty50-historical-data (MIT)
#  - 1-minute NIFTY option candles:   Ved-Aghera-15/dhan-nifty-sensex-options-1min (free to use, as-is, from DhanHQ)
#  - 1-minute NIFTY option candles, 2017 to 2020, monthly expiries: Aparna Bhat, Zenodo 10899828 (CC0)
#  - daily India VIX, 2010 to Apr 2023: Gaurav7888/Predicting_Market_Volatility (for estimated 2017-2021 option prices)
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
index="$root/data/raw/nifty50-historical-data"
options="$root/data/raw/dhan-options"
if [ -d "$index/.git" ]; then git -C "$index" pull --ff-only; else
  git clone --depth 1 https://github.com/technovusin/nifty50-historical-data "$index"
fi

mkdir -p "$options"
cd "$options"
url=https://github.com/Ved-Aghera-15/dhan-nifty-sensex-options-1min/releases/download/data-v1
while read -r sum file; do
  curl -fSL -C - -o "$file" "$url/$file"
  echo "$sum  $file" | sha256sum -c -
  tar xf "$file" --no-same-owner
done <<'SUMS'
171b043754311d73a09487b50b87787af62db8e540e1ef0629b47fa95e8a7d71 dhan_rolling_2021.tar
24b7d90ee976d00a3d076c27b37ae0f64c59f1c9dd622d6e1d95a77e4f177f8b dhan_rolling_2022.tar
e9e64281c7a3b837862ca074c156d3ba3a8eff12f27bf95bfb3a4fa79d21a872 dhan_rolling_2023.tar
7abed06cdc0350e8c56cffdffb2d003c0494bee9be6a88694d1f74e0533f2929 dhan_rolling_2024.tar
efe5c38fbf8f15773229e73ebdd534866211a38ad907100e0f7682bbfd930107 dhan_rolling_2025.tar
6462bd1ee2a760cec490cc0497eeeaefbd42b746f74dfbdea12e8c6188e3e9ee dhan_rolling_2026.tar
6e27f228e774f4f9774c45804dc4d598b3d743fceedf9daf3c4210d5e0f3fbf2 dhan_live_expiry_contracts.tar
SUMS
python3 "$root/scripts/build_options.py"
python3 "$root/scripts/build_new_days.py"

mkdir -p "$root/data/raw/india-vix"
curl -fSL -o "$root/data/raw/india-vix/NSE_INDIAVIX_1D.csv" \
  "https://raw.githubusercontent.com/Gaurav7888/Predicting_Market_Volatility/main/NSE_INDIAVIX%2C%201D.csv"
echo "02f34641dda52bec988c60ff728ed2e79c3253d2e48b2af73f27549de6d3f348  $root/data/raw/india-vix/NSE_INDIAVIX_1D.csv" | sha256sum -c -

older="$root/data/raw/bhat-2017-2020"
mkdir -p "$older"
zenodo=https://zenodo.org/api/records/10899828/files
curl -fSL -C - -o "$older/options.zip" "$zenodo/Nifty%20Options%20Data.zip/content"
curl -fSL -C - -o "$older/spot_futures.zip" "$zenodo/Nifty%20spot%20and%20futures%20data.zip/content"
md5sum -c - <<SUMS
717d15361af52d1d654b4909d998967e  $older/options.zip
240aecc77a7275ec2f05a092b976bf91  $older/spot_futures.zip
SUMS
python3 "$root/scripts/build_monthly_options.py"
