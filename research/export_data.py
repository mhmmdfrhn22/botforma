"""Unduh OHLCV semua saham (default 5 tahun) lalu simpan ke data/ohlcv.csv.gz (format panjang)."""
import sys
import pandas as pd
from idxbot import config, data

period = sys.argv[1] if len(sys.argv) > 1 else "5y"
raw = data.download(config.tickers(), period=period, chunk_size=150)
frames = []
for t, df in raw.items():
    d = df[["Open", "High", "Low", "Close", "Volume"]].copy()
    d.insert(0, "ticker", t)
    frames.append(d.rename_axis("date").reset_index())
out = pd.concat(frames, ignore_index=True)
out["date"] = pd.to_datetime(out["date"]).dt.strftime("%Y-%m-%d")
import os
os.makedirs("data", exist_ok=True)
out.to_csv("data/ohlcv.csv.gz", index=False, float_format="%.4f", compression="gzip")
print(len(raw), "saham", len(out), "baris")
