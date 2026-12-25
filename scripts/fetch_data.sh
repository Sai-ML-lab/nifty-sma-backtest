#!/usr/bin/env bash
# Download the public 1-minute NIFTY 50 index candles used by this project (MIT licence).
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
dest="$root/data/raw/nifty50-historical-data"
if [ -d "$dest/.git" ]; then
  git -C "$dest" pull --ff-only
else
  git clone --depth 1 https://github.com/technovusin/nifty50-historical-data "$dest"
fi
git -C "$dest" rev-parse HEAD
