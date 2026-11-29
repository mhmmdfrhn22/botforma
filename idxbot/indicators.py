"""Indikator teknikal, dihitung pakai pandas murni (tanpa TA-Lib)."""

from __future__ import annotations

import numpy as np
import pandas as pd


def ema(s: pd.Series, n: int) -> pd.Series:
    return s.ewm(span=n, adjust=False, min_periods=n).mean()


def sma(s: pd.Series, n: int) -> pd.Series:
    return s.rolling(n, min_periods=n).mean()


def wilder(s: pd.Series, n: int) -> pd.Series:
    return s.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()


def rsi(close: pd.Series, n: int = 14) -> pd.Series:
    d = close.diff()
    au = wilder(d.clip(lower=0), n)
    ad = wilder(-d.clip(upper=0), n)
    rs = au / ad.replace(0, np.nan)
    out = 100 - 100 / (1 + rs)
    out = out.mask((ad == 0) & (au > 0), 100.0)
    out = out.mask((ad == 0) & (au == 0), 50.0)
    return out


def true_range(df: pd.DataFrame) -> pd.Series:
    pc = df["Close"].shift(1)
    return pd.concat(
        [df["High"] - df["Low"], (df["High"] - pc).abs(), (df["Low"] - pc).abs()], axis=1
    ).max(axis=1)


def compute(df: pd.DataFrame) -> pd.DataFrame:
    """Tambahkan semua kolom indikator ke OHLCV harian.

    Kolom wajib: Open, High, Low, Close, Volume (index = tanggal, urut naik).
    """
    out = df.copy()
    c, h, l, v = out["Close"], out["High"], out["Low"], out["Volume"]

    out["ema5"] = ema(c, 5)
    out["ema20"] = ema(c, 20)
    out["ema50"] = ema(c, 50)
    out["sma200"] = sma(c, 200)

    out["rsi"] = rsi(c, 14)

    macd = ema(c, 12) - ema(c, 26)
    sig = macd.ewm(span=9, adjust=False, min_periods=9).mean()
    out["macd"] = macd
    out["macd_signal"] = sig
    out["macd_hist"] = macd - sig

    ll = l.rolling(14, min_periods=14).min()
    hh = h.rolling(14, min_periods=14).max()
    rng = (hh - ll).replace(0, np.nan)
    k_raw = 100 * (c - ll) / rng
    out["stoch_k"] = k_raw.rolling(3, min_periods=3).mean()
    out["stoch_d"] = out["stoch_k"].rolling(3, min_periods=3).mean()

    tr = true_range(out)
    out["atr"] = wilder(tr, 14)
    out["atr_pct"] = out["atr"] / c * 100

    up = h.diff()
    dn = -l.diff()
    pdm = pd.Series(np.where((up > dn) & (up > 0), up, 0.0), index=out.index)
    mdm = pd.Series(np.where((dn > up) & (dn > 0), dn, 0.0), index=out.index)
    atr_w = wilder(tr, 14).replace(0, np.nan)
    pdi = 100 * wilder(pdm, 14) / atr_w
    mdi = 100 * wilder(mdm, 14) / atr_w
    dx = 100 * (pdi - mdi).abs() / (pdi + mdi).replace(0, np.nan)
    out["pdi"] = pdi
    out["mdi"] = mdi
    out["adx"] = wilder(dx, 14)

    out["hh20_prev"] = h.shift(1).rolling(20, min_periods=20).max()
    out["ll5"] = l.rolling(5, min_periods=1).min()
    out["avg_vol20"] = v.shift(1).rolling(20, min_periods=10).mean()
    out["value"] = c * v
    out["avg_val20"] = out["value"].shift(1).rolling(20, min_periods=10).mean()
    out["chg_pct"] = (c / c.shift(1) - 1) * 100

    day_rng = (h - l).replace(0, np.nan)
    out["close_pos"] = ((c - l) / day_rng).fillna(0.5)

    out["vol_pace"] = v / out["avg_vol20"].replace(0, np.nan)
    return out


def apply_live_pace(df: pd.DataFrame, session_fraction: float | None) -> pd.DataFrame:
    """Saat bursa masih buka, volume hari ini belum penuh.

    Volume bar terakhir dibandingkan dengan rata-rata x porsi sesi yang sudah lewat,
    supaya 'volume 2x' jam 10 pagi berarti 2x laju normal, bukan 2x volume sehari penuh.
    """
    if session_fraction is None or df.empty:
        return df
    frac = max(min(session_fraction, 1.0), 0.08)
    df = df.copy()
    last = df.index[-1]
    avg = df.at[last, "avg_vol20"]
    if pd.notna(avg) and avg > 0:
        df.at[last, "vol_pace"] = df.at[last, "Volume"] / (avg * frac)
    return df
