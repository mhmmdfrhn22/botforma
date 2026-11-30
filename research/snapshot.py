"""Ambil bar 5 menit & harian hari ini untuk beberapa saham, simpan ke data/snap_*.csv."""
import os, sys
import pandas as pd
import yfinance as yf

tickers = [t.strip().upper() for t in sys.argv[1].split(",")]
syms = [f"{t}.JK" for t in tickers]
os.makedirs("data", exist_ok=True)
m5 = yf.download(syms, period="2d", interval="5m", group_by="ticker", auto_adjust=False, progress=False, threads=False)
d1 = yf.download(syms, period="10d", interval="1d", group_by="ticker", auto_adjust=False, progress=False, threads=False)
rows5, rows1 = [], []
for t, s in zip(tickers, syms):
    for frame, rows in ((m5, rows5), (d1, rows1)):
        try:
            df = frame[s].dropna(how="all").copy()
        except KeyError:
            continue
        df.insert(0, "ticker", t)
        rows.append(df.reset_index())
pd.concat(rows5).to_csv("data/snap_5m.csv", index=False)
pd.concat(rows1).to_csv("data/snap_1d.csv", index=False)
print("ok", len(rows5), len(rows1))
