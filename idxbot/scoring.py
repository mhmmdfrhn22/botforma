"""Mesin skor: aturan indikator -> poin -> sinyal BUY / WAIT / SELL.

Setiap aturan mengembalikan Series poin per bar di rentang kira-kira -1..+1.
Poin dikali bobot dari preset (config/presets.yaml), lalu dijumlah jadi skor.
Karena semua dihitung vektor, fungsi yang sama dipakai untuk sinyal live dan backtest.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Callable

import numpy as np
import pandas as pd

from . import ticks
from .fmt import rp

# ---------------------------------------------------------------------------
# Aturan
# ---------------------------------------------------------------------------


def _s(values, df) -> pd.Series:
    return pd.Series(values, index=df.index, dtype=float)


def r_breakout_20d(df, lookback: int = 20):
    hh = df["High"].shift(1).rolling(lookback, min_periods=lookback).max()
    return _s(np.where(df["Close"] > hh, 1.0, 0.0), df).where(hh.notna(), 0.0)


def d_breakout_20d(row, pts, lookback: int = 20):
    if pts > 0:
        return f"Breakout {lookback}H"
    return f"Belum breakout (high {lookback}H {rp(row.get('hh20_prev'))})"


def r_volume_pace(df, strong: float = 2.0, ok: float = 1.5, weak: float = 0.7):
    p = df["vol_pace"]
    v = np.select([p >= strong, p >= ok, p < weak], [1.0, 0.5, -0.5], 0.0)
    return _s(v, df).where(p.notna(), 0.0)


def d_volume_pace(row, pts, **_):
    p = row.get("vol_pace")
    if pd.isna(p):
        return "Volume n/a"
    return f"Vol {p:.1f}x".replace(".", ",") + (" sepi" if pts < 0 else "")


def r_trend_ema(df):
    c, e20, e50 = df["Close"], df["ema20"], df["ema50"]
    v = np.select([(c > e20) & (e20 > e50), (c < e20) & (e20 < e50)], [1.0, -1.0], 0.0)
    return _s(v, df)


def d_trend_ema(row, pts):
    return {1: "Tren naik (EMA20>EMA50)", -1: "Tren turun (EMA)"}.get(int(np.sign(pts)), "Tren campur")


def r_above_sma200(df):
    return _s(np.where(df["Close"] > df["sma200"], 1.0, 0.0), df).where(df["sma200"].notna(), 0.0)


def d_above_sma200(row, pts):
    if pd.isna(row.get("sma200")):
        return "SMA200 n/a"
    return "Di atas SMA200" if pts > 0 else f"Di bawah SMA200 ({rp(row.get('sma200'))})"


def r_stack_ma(df):
    c, e20, e50, s200 = df["Close"], df["ema20"], df["ema50"], df["sma200"]
    v = np.select(
        [(c > e20) & (e20 > e50) & (e50 > s200), (c < e20) & (e20 < e50) & (e50 < s200)],
        [1.0, -1.0],
        0.0,
    )
    return _s(v, df)


def d_stack_ma(row, pts):
    return {1: "MA tersusun naik", -1: "MA tersusun turun"}.get(int(np.sign(pts)), "MA belum rapi")


def r_rsi_zone(df, low: float = 55, high: float = 75, overbought: float = 82):
    r = df["rsi"]
    v = np.select([(r >= low) & (r <= high), r > overbought], [1.0, -1.0], 0.0)
    return _s(v, df).where(r.notna(), 0.0)


def d_rsi_zone(row, pts, **_):
    r = row.get("rsi")
    if pd.isna(r):
        return "RSI n/a"
    return f"RSI {r:.0f}" + (" jenuh beli" if pts < 0 else "")


def r_macd_rising(df):
    h, hp = df["macd_hist"], df["macd_hist"].shift(1)
    v = np.select([(h > 0) & (h > hp), (h < 0) & (h < hp)], [1.0, -1.0], 0.0)
    return _s(v, df)


def d_macd_rising(row, pts):
    return {1: "MACD menguat", -1: "MACD melemah"}.get(int(np.sign(pts)), "MACD netral")


def r_adx_trend(df, min_adx: float = 20):
    a, p, m = df["adx"], df["pdi"], df["mdi"]
    v = np.select([(a >= min_adx) & (p > m), (a >= min_adx) & (m > p)], [1.0, -1.0], 0.0)
    return _s(v, df)


def d_adx_trend(row, pts, **_):
    a = row.get("adx")
    if pd.isna(a):
        return "ADX n/a"
    return {1: f"ADX {a:.0f} tren naik", -1: f"ADX {a:.0f} tren turun"}.get(int(np.sign(pts)), f"ADX {a:.0f} lemah")


def r_close_near_high(df, pct_: float = 0.7):
    cp = df["close_pos"]
    return _s(np.select([cp >= pct_, cp <= 0.3], [1.0, -0.5], 0.0), df)


def d_close_near_high(row, pts, **_):
    return {1: "Dekat high hari ini", -1: "Dekat low hari ini"}.get(int(np.sign(pts)), "Tengah range")


def r_stoch_overbought(df, level: float = 90):
    return _s(np.where(df["stoch_k"] > level, -1.0, 0.0), df)


def d_stoch_overbought(row, pts, **_):
    k = row.get("stoch_k")
    if pd.isna(k):
        return "Stoch n/a"
    return f"Stoch {k:.0f}" + (" jenuh" if pts < 0 else "")


def r_stoch_cross_up(df, oversold: float = 25):
    k, d = df["stoch_k"], df["stoch_d"]
    cross = (k > d) & (k.shift(1) <= d.shift(1))
    recent = cross | cross.shift(1, fill_value=False)
    low = k.rolling(3, min_periods=1).min() < oversold
    return _s(np.where(recent & low, 1.0, 0.0), df)


def d_stoch_cross_up(row, pts, **_):
    k = row.get("stoch_k")
    if pd.isna(k):
        return "Stoch n/a"
    return f"Stoch cross up dari oversold ({k:.0f})" if pts > 0 else f"Stoch {k:.0f}"


def r_rsi_rebound(df, level: float = 30, lookback: int = 3):
    r = df["rsi"]
    was_low = r.rolling(lookback, min_periods=1).min() < level
    return _s(np.where(was_low & (r > level) & (r > r.shift(1)), 1.0, 0.0), df)


def d_rsi_rebound(row, pts, **_):
    r = row.get("rsi")
    if pd.isna(r):
        return "RSI n/a"
    return f"RSI pulih dari oversold ({r:.0f})" if pts > 0 else f"RSI {r:.0f}"


def r_close_above_ema5(df):
    return _s(np.where(df["Close"] > df["ema5"], 1.0, -0.5), df).where(df["ema5"].notna(), 0.0)


def d_close_above_ema5(row, pts):
    return "Di atas EMA5" if pts > 0 else "Di bawah EMA5"


def r_bullish_candle(df, min_pos: float = 0.6):
    c, o, cp = df["Close"], df["Open"], df["close_pos"]
    return _s(np.select([(c > o) & (cp >= min_pos), (c < o) & (cp <= 0.3)], [1.0, -0.5], 0.0), df)


def d_bullish_candle(row, pts, **_):
    return {1: "Candle bullish", -1: "Candle merah lemah"}.get(int(np.sign(pts)), "Candle netral")


def r_pullback_ema20(df, lookback: int = 3, tol: float = 0.015):
    up = df["ema20"] > df["ema50"]
    touched = df["Low"].rolling(lookback, min_periods=1).min() <= df["ema20"] * (1 + tol)
    return _s(np.where(up & touched & (df["Close"] > df["ema20"]), 1.0, 0.0), df)


def d_pullback_ema20(row, pts, **_):
    return "Pantul dari EMA20" if pts > 0 else f"EMA20 {rp(row.get('ema20'))}"


RULES: dict[str, tuple[Callable, Callable]] = {
    "breakout_20d": (r_breakout_20d, d_breakout_20d),
    "volume_pace": (r_volume_pace, d_volume_pace),
    "trend_ema": (r_trend_ema, d_trend_ema),
    "above_sma200": (r_above_sma200, d_above_sma200),
    "stack_ma": (r_stack_ma, d_stack_ma),
    "rsi_zone": (r_rsi_zone, d_rsi_zone),
    "macd_rising": (r_macd_rising, d_macd_rising),
    "adx_trend": (r_adx_trend, d_adx_trend),
    "close_near_high": (r_close_near_high, d_close_near_high),
    "stoch_overbought": (r_stoch_overbought, d_stoch_overbought),
    "stoch_cross_up": (r_stoch_cross_up, d_stoch_cross_up),
    "rsi_rebound": (r_rsi_rebound, d_rsi_rebound),
    "close_above_ema5": (r_close_above_ema5, d_close_above_ema5),
    "bullish_candle": (r_bullish_candle, d_bullish_candle),
    "pullback_ema20": (r_pullback_ema20, d_pullback_ema20),
}

# Aturan yang hanya bisa mengurangi skor (tidak dihitung ke skor maksimal).
PENALTY_ONLY = {"stoch_overbought"}

# ---------------------------------------------------------------------------
# Preset
# ---------------------------------------------------------------------------


@dataclass
class Preset:
    key: str
    label: str
    description: str
    rules: list[dict]
    filters: dict
    buy: float
    sell: float
    exits: dict = field(default_factory=dict)

    @property
    def max_score(self) -> float:
        return float(
            sum(max(r.get("weight", 1), 0) for r in self.rules if r["name"] not in PENALTY_ONLY)
        )

    @classmethod
    def from_dict(cls, key: str, d: dict) -> "Preset":
        for r in d.get("rules", []):
            if r["name"] not in RULES:
                raise ValueError(f"Preset {key}: aturan '{r['name']}' tidak dikenal. Pilihan: {sorted(RULES)}")
        th = d.get("thresholds", {})
        return cls(
            key=key,
            label=d.get("label", key),
            description=d.get("description", ""),
            rules=d.get("rules", []),
            filters=d.get("filters", {}),
            buy=float(th.get("buy", 7)),
            sell=float(th.get("sell", 0)),
            exits=d.get("exits", {}),
        )


def _params(rule: dict) -> dict:
    p = dict(rule.get("params", {}) or {})
    # 'pct' bentrok dengan helper format; terima 'pct' di YAML, teruskan sebagai pct_
    if "pct" in p:
        p["pct_"] = p.pop("pct")
    return p


def filter_mask(df: pd.DataFrame, f: dict) -> pd.Series:
    m = pd.Series(True, index=df.index)
    if "min_avg_value" in f:
        m &= df["avg_val20"].fillna(0) >= float(f["min_avg_value"])
    if "min_price" in f:
        m &= df["Close"] >= float(f["min_price"])
    if "max_price" in f:
        m &= df["Close"] <= float(f["max_price"])
    if "min_atr_pct" in f:
        m &= df["atr_pct"].fillna(0) >= float(f["min_atr_pct"])
    if "max_atr_pct" in f:
        m &= df["atr_pct"].fillna(999) <= float(f["max_atr_pct"])
    if "max_change_today" in f:
        m &= df["chg_pct"].fillna(0) <= float(f["max_change_today"])
    if "min_change_today" in f:
        m &= df["chg_pct"].fillna(0) >= float(f["min_change_today"])
    if f.get("require_sma200"):
        m &= df["sma200"].notna()
    return m


def evaluate(df: pd.DataFrame, preset: Preset) -> pd.DataFrame:
    """Skor setiap bar untuk satu preset. df harus sudah lewat indicators.compute."""
    out = pd.DataFrame(index=df.index)
    total = pd.Series(0.0, index=df.index)
    for rule in preset.rules:
        fn, _ = RULES[rule["name"]]
        pts = fn(df, **_params(rule)).fillna(0.0) * float(rule.get("weight", 1))
        out[rule["name"]] = pts
        total += pts
    out["score"] = total.round(2)
    out["pass"] = filter_mask(df, preset.filters)
    out["signal"] = np.select(
        [out["pass"] & (out["score"] >= preset.buy), out["score"] <= preset.sell],
        ["BUY", "SELL"],
        "WAIT",
    )
    return out


def explain(row: pd.Series, ev_row: pd.Series, preset: Preset) -> list[tuple[str, str]]:
    """Daftar (tanda, teks) per aturan pada satu bar. Tanda mengikuti poin aturan."""
    items = []
    for rule in preset.rules:
        _, desc = RULES[rule["name"]]
        pts = float(ev_row.get(rule["name"], 0.0))
        mark = "+" if pts > 0 else ("-" if pts < 0 else "·")
        items.append((mark, desc(row, pts, **_params(rule))))
    return items


# ---------------------------------------------------------------------------
# Level entry / SL / TP dan ukuran lot
# ---------------------------------------------------------------------------


@dataclass
class Levels:
    entry: int
    sl: int
    tp1: int
    tp2: int

    @property
    def sl_pct(self) -> float:
        return (self.sl / self.entry - 1) * 100

    @property
    def tp1_pct(self) -> float:
        return (self.tp1 / self.entry - 1) * 100

    @property
    def tp2_pct(self) -> float:
        return (self.tp2 / self.entry - 1) * 100


def compute_levels(entry: float, atr: float, exits: dict) -> Levels:
    sl_atr = float(exits.get("sl_atr", 1.0))
    sl_min = float(exits.get("sl_min_pct", 1.5)) / 100
    sl_max = float(exits.get("sl_max_pct", 6.0)) / 100
    r1, r2 = (exits.get("tp_r") or [1.5, 3.0])[:2]

    dist = sl_atr * atr if (atr and not math.isnan(atr)) else entry * sl_min
    dist = min(max(dist, entry * sl_min), entry * sl_max)
    sl = ticks.round_down(entry - dist)
    if sl >= entry:
        sl = int(entry - ticks.tick_size(entry))
    risk = entry - sl
    tp1 = ticks.round_up(entry + float(r1) * risk)
    tp2 = ticks.round_up(entry + float(r2) * risk)
    return Levels(int(round(entry)), int(sl), int(tp1), int(tp2))


def position_size(levels: Levels, capital: float, risk_rp: float, buy_fee: float = 0.0015) -> dict:
    per_lot_risk = (levels.entry - levels.sl) * 100
    lots_risk = math.floor(risk_rp / per_lot_risk) if per_lot_risk > 0 else 0
    lots_cap = math.floor(capital / (levels.entry * 100 * (1 + buy_fee)))
    lots = max(min(lots_risk, lots_cap), 0)
    return {
        "lots": lots,
        "cost": lots * levels.entry * 100,
        "risk": lots * per_lot_risk,
        "lots_allin": lots_cap,
        "risk_allin": lots_cap * per_lot_risk,
    }


def summarize_row(ticker: str, df: pd.DataFrame, ev: pd.DataFrame, preset: Preset, i: int = -1) -> dict:
    """Ringkasan satu saham pada bar ke-i (default terakhir)."""
    row = df.iloc[i].copy()
    e = ev.iloc[i]
    lv = compute_levels(float(row["Close"]), float(row.get("atr", np.nan)), preset.exits)
    return {
        "ticker": ticker,
        "preset": preset.key,
        "date": df.index[i],
        "signal": e["signal"],
        "score": float(e["score"]),
        "max_score": preset.max_score,
        "passed": bool(e["pass"]),
        "price": float(row["Close"]),
        "chg_pct": float(row.get("chg_pct", np.nan)),
        "avg_val20": float(row.get("avg_val20", np.nan)),
        "vol_pace": float(row.get("vol_pace", np.nan)),
        "atr_pct": float(row.get("atr_pct", np.nan)),
        "rsi": float(row.get("rsi", np.nan)),
        "levels": lv,
        "reasons": explain(row, e, preset),
    }
