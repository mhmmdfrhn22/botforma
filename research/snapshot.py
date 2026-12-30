"""Ambil bar harian (dan 5 menit kalau daftar pendek) lalu simpan ke data/snap_*.csv.
Argumen 'ALL' = semua saham di config/tickers.txt, hanya bar harian 2 bulan."""
import os, sys
import pandas as pd
import yfinance as yf

arg = sys.argv[1].strip()
os.makedirs("data", exist_ok=True)
if arg.startswith("ALL"):
    from idxbot import config, data
    period = arg.split(":", 1)[1] if ":" in arg else "3mo"
    raw = data.download(config.tickers(), period=period, chunk_size=150)
    idx = yf.download("^JKSE", period=period, interval="1d", auto_adjust=False, progress=False, threads=False)
    if isinstance(idx.columns, pd.MultiIndex):
        idx.columns = idx.columns.get_level_values(0)
    idx[["Open", "High", "Low", "Close", "Volume"]].rename_axis("Date").reset_index().to_csv("data/snap_index.csv", index=False)
    rows = []
    for t, df in raw.items():
        d = df[["Open", "High", "Low", "Close", "Volume"]].copy()
        d.insert(0, "ticker", t)
        rows.append(d.rename_axis("Date").reset_index())
    pd.concat(rows).to_csv("data/snap_1d.csv", index=False)
    pd.DataFrame().to_csv("data/snap_5m.csv", index=False)
    print("ok ALL", len(rows))
    sys.exit(0)
tickers = [t.strip().upper() for t in arg.split(",")]
syms = [f"{t}.JK" for t in tickers]
m5 = yf.download(syms, period="60d", interval="5m", group_by="ticker", auto_adjust=False, progress=False, threads=False)
d1 = yf.download(syms, period="10d", interval="1d", group_by="ticker", auto_adjust=False, progress=False, threads=False)
rows5, rows1 = [], []
for t, s in zip(tickers, syms):
    for frame, rows in ((m5, rows5), (d1, rows1)):
        try:
            df = frame[s].dropna(how="all").copy() if len(syms) > 1 else frame.dropna(how="all").copy()
        except KeyError:
            continue
        df.insert(0, "ticker", t)
        rows.append(df.reset_index())
pd.concat(rows5).to_csv("data/snap_5m.csv", index=False)
pd.concat(rows1).to_csv("data/snap_1d.csv", index=False)
print("ok", len(rows5), len(rows1))
