"""Data harga sintetis untuk pengujian tanpa internet."""

from __future__ import annotations

import numpy as np
import pandas as pd


def random_walk(n=300, start=1000.0, drift=0.0005, vol=0.02, seed=0, end=None, base_volume=5_000_000):
    rng = np.random.default_rng(seed)
    rets = rng.normal(drift, vol, n)
    close = start * np.exp(np.cumsum(rets))
    open_ = close * (1 + rng.normal(0, vol / 3, n))
    high = np.maximum(open_, close) * (1 + np.abs(rng.normal(0, vol / 2, n)))
    low = np.minimum(open_, close) * (1 - np.abs(rng.normal(0, vol / 2, n)))
    volume = base_volume * np.exp(rng.normal(0, 0.3, n))
    idx = pd.bdate_range(end=end or pd.Timestamp.today().normalize(), periods=n)
    return pd.DataFrame({"Open": open_, "High": high, "Low": low, "Close": close, "Volume": volume}, index=idx)


def breakout(n=300, seed=1, end=None):
    """Tren naik pelan lalu hari terakhir breakout +8% dengan volume 4x."""
    df = random_walk(n, start=800, drift=0.0015, vol=0.035, seed=seed, end=end, base_volume=40_000_000)
    hh = df["High"].iloc[-21:-1].max()
    last = df.index[-1]
    prev_close = df["Close"].iloc[-2]
    new_close = max(prev_close * 1.08, hh * 1.03)
    df.loc[last, "Open"] = prev_close * 1.01
    df.loc[last, "Close"] = new_close
    df.loc[last, "High"] = new_close * 1.005
    df.loc[last, "Low"] = prev_close * 1.0
    df.loc[last, "Volume"] = df["Volume"].iloc[-21:-1].mean() * 4
    return df


def universe(end=None) -> dict[str, pd.DataFrame]:
    out = {f"T{i:03d}": random_walk(seed=i, end=end, base_volume=20_000_000) for i in range(40)}
    out["BOOM"] = breakout(end=end)
    out["TPIA"] = random_walk(start=2000, drift=-0.002, seed=99, end=end, base_volume=50_000_000)
    return out


def gap_down(n=300, seed=7, end=None, gap=-0.06, prev_chg=-0.05):
    """Kemarin merah, hari ini dibuka turun `gap` lalu memantul ke atas trigger."""
    df = random_walk(n, start=500, vol=0.02, seed=seed, end=end, base_volume=40_000_000)
    i1, i0 = df.index[-1], df.index[-2]
    pc2 = df["Close"].iloc[-3]
    pc = round(pc2 * (1 + prev_chg))
    df.loc[i0, ["Open", "High", "Low", "Close"]] = [pc2, pc2 * 1.005, pc * 0.995, pc]
    op = round(pc * (1 + gap))
    df.loc[i1, ["Open", "Low", "High", "Close"]] = [op, op, op * 1.05, op * 1.04]
    return df
