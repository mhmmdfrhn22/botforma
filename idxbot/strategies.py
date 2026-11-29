"""Strategi yang lolos uji data asli BEI 2022-2026 (Yahoo, cocok dengan data resmi IDX).

1. gap_rebound  (daytrade)
   Saham likuid yang kemarin merah lalu pagi ini dibuka turun 4-14% dari penutupan kemarin.
   Beli kalau harga naik ke trigger (open + 1%), jual sebelum penutupan hari yang sama.
   SL 8% di bawah harga beli. Pembukaan BEI sering 'kebanting' oleh order panik di pre-opening,
   lalu memantul di sesi reguler.

2. bsjp  (beli sore jual pagi)
   Saham likuid yang hari ini naik 7-30% tapi TIDAK tutup di harga tertinggi (bukan ARA terkunci,
   jadi masih bisa dibeli). Beli di harga penutupan, jual besok di harga pembukaan.

Semua angka hasil backtest ada di README dan di laporan backtest mingguan.
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd

from .ticks import round_down, round_up, tick_size


def _lots(entry: float, sl: float | None, capital: float, risk: float, buy_fee: float) -> dict:
    allin = int(capital // (entry * 100 * (1 + buy_fee))) if entry > 0 else 0
    if sl is None or entry <= sl:
        return {"allin": allin, "risk_lots": allin, "risk_rp": 0.0}
    per_lot = (entry - sl) * 100
    lots = min(allin, int(risk // per_lot)) if per_lot > 0 else allin
    return {"allin": allin, "risk_lots": lots, "risk_rp": lots * per_lot}


def _liquid(row: pd.Series, cfg: dict) -> bool:
    v = row.get("avg_val20")
    return v == v and v >= float(cfg.get("min_avg_value", 5e9))


# ---------- sinyal live ----------

def gap_signals(prepared: dict[str, pd.DataFrame], cfg: dict, capital: float, risk: float, buy_fee: float) -> list[dict]:
    """Baris terakhir tiap saham = hari ini (bar live)."""
    out = []
    gmin, gmax = float(cfg.get("gap_min_pct", -14)) / 100, float(cfg.get("gap_max_pct", -4)) / 100
    prev_max = float(cfg.get("prev_change_max_pct", 0))
    trig_pct = float(cfg.get("trigger_pct", 1)) / 100
    max_pct = float(cfg.get("max_entry_pct", 2)) / 100
    sl_pct = float(cfg.get("sl_pct", 8)) / 100
    for t, df in prepared.items():
        if len(df) < 3:
            continue
        today, prev = df.iloc[-1], df.iloc[-2]
        pc, op = float(prev["Close"]), float(today["Open"])
        if not (pc >= float(cfg.get("min_price", 50)) and op > 0 and _liquid(today, cfg)):
            continue
        gap = op / pc - 1
        if not (gmin < gap <= gmax) or not (prev["chg_pct"] <= prev_max):
            continue
        trigger = float(round_up(op * (1 + trig_pct)))
        max_entry = max(trigger, float(round_down(op * (1 + max_pct))))
        sl = float(round_down(trigger * (1 - sl_pct)))
        lots = _lots(trigger, sl, capital, risk, buy_fee)
        out.append(
            {
                "ticker": t,
                "prev_close": pc,
                "open": op,
                "price": float(today["Close"]),
                "high": float(today["High"]),
                "low": float(today["Low"]),
                "gap_pct": gap * 100,
                "trigger": trigger,
                "max_entry": max_entry,
                "too_late": float(today["Close"]) > max_entry,
                "sl": sl,
                "triggered": float(today["High"]) >= trigger,
                "avg_val20": float(today["avg_val20"]),
                **lots,
            }
        )
    out.sort(key=lambda r: r["gap_pct"])  # gap paling dalam dulu (paling kuat di backtest)
    return out


def gap_watchlist(prepared: dict[str, pd.DataFrame], cfg: dict, i: int = -1) -> list[dict]:
    """Saham yang besok bisa jadi sinyal Gap Down: likuid dan hari ini (baris i) turun cukup dalam.

    Diurutkan dari penurunan terdalam: di data 2022–2026 itu prediktor paling konsisten
    untuk peluang gap down besok (turun >=5%: ±1 dari 9 jadi sinyal; turun 3–5%: ±1 dari 50).
    """
    out = []
    prev_max = float(cfg.get("prev_change_max_pct", -3))
    gmax = float(cfg.get("gap_max_pct", -4)) / 100
    gmin = float(cfg.get("gap_min_pct", -14)) / 100
    tp = float(cfg.get("trigger_pct", 1)) / 100
    mx = float(cfg.get("max_entry_pct", 2)) / 100
    for t, df in prepared.items():
        if len(df) < abs(i) + 1:
            continue
        row = df.iloc[i]
        val = df["value"].iloc[: len(df) + i + 1].tail(20)
        if len(val) < 10 or val.mean() < float(cfg.get("min_avg_value", 5e9)):
            continue
        c = float(row["Close"])
        if c < float(cfg.get("min_price", 50)) or not (row["chg_pct"] <= prev_max):
            continue
        typical_open = c * (1 + (gmax + gmin) / 4)  # sekitar -4,5%: titik tengah bawah zona, dipakai hitung tick
        tk = float(tick_size(typical_open))
        out.append(
            {
                "ticker": t,
                "close": c,
                "chg_pct": float(row["chg_pct"]),
                "zone_hi": float(round_down(c * (1 + gmax))),
                "zone_lo": float(round_up(c * (1 + gmin) * 1.0001)),
                "ticks_trigger": max(1, math.ceil(typical_open * tp / tk - 1e-9)),
                "ticks_max": max(1, math.floor(typical_open * mx / tk + 1e-9)),
                "avg_val20": float(val.mean()),
            }
        )
    for r in out:
        r["ticks_max"] = max(r["ticks_max"], r["ticks_trigger"])
    out.sort(key=lambda r: r["chg_pct"])
    return out


def bsjp_signals(prepared: dict[str, pd.DataFrame], cfg: dict, capital: float, buy_fee: float, i: int = -1) -> list[dict]:
    """i=-1: hari ini (dipakai jam 15.40). Di pagi hari, baris terakhir = kemarin."""
    out = []
    lo, hi = float(cfg.get("change_min_pct", 7)), float(cfg.get("change_max_pct", 30))
    for t, df in prepared.items():
        if len(df) < abs(i) + 1:
            continue
        row = df.iloc[i]
        c = float(row["Close"])
        if not (c >= float(cfg.get("min_price", 50)) and _liquid(row, cfg)):
            continue
        if not (lo < row["chg_pct"] <= hi) or not (c < float(row["High"])):
            continue
        out.append(
            {
                "ticker": t,
                "price": c,
                "chg_pct": float(row["chg_pct"]),
                "high": float(row["High"]),
                "avg_val20": float(row["avg_val20"]),
                "allin": _lots(c, None, capital, 0, buy_fee)["allin"],
                "date": df.index[i],
            }
        )
    out.sort(key=lambda r: r["avg_val20"], reverse=True)
    return out


def gap_result(r: dict, fees: dict) -> float | None:
    """Hasil net (%) sinyal gap hari ini kalau dibeli di trigger dan dijual di close. None kalau tidak kena trigger."""
    if not r["triggered"]:
        return None
    exit_px = r["sl"] if r["low"] <= r["sl"] else r["price"]
    return (exit_px * (1 - fees["sell"]) / (r["trigger"] * (1 + fees["buy"])) - 1) * 100


# ---------- backtest (tervektorisasi, per saham) ----------

def _tick(p):
    return np.select([p < 200, p < 500, p < 2000, p < 5000], [1, 2, 5, 10], 25)


def gap_trades(df: pd.DataFrame, cfg: dict, fees: dict) -> pd.DataFrame:
    c, o, h, l = (df[k].to_numpy(float) for k in ["Close", "Open", "High", "Low"])
    pc = np.roll(c, 1)
    pc[0] = np.nan
    prev_chg = np.roll(df["chg_pct"].to_numpy(float), 1)
    prev_chg[0] = np.nan
    val = df["avg_val20"].to_numpy(float)
    gap = o / pc - 1
    gmin, gmax = float(cfg.get("gap_min_pct", -14)) / 100, float(cfg.get("gap_max_pct", -4)) / 100
    sig = (
        (pc >= float(cfg.get("min_price", 50)))
        & (val >= float(cfg.get("min_avg_value", 5e9)))
        & (gap > gmin)
        & (gap <= gmax)
        & (prev_chg <= float(cfg.get("prev_change_max_pct", 0)))
    )
    raw = o * (1 + float(cfg.get("trigger_pct", 1)) / 100)
    t = _tick(raw)
    trig = np.ceil(raw / t) * t
    sl_raw = trig * (1 - float(cfg.get("sl_pct", 8)) / 100)
    t2 = _tick(sl_raw)
    sl = np.floor(sl_raw / t2) * t2
    filled = sig & (h >= trig)
    exit_px = np.where(l <= sl, sl, c)
    net = exit_px * (1 - fees["sell"]) / (trig * (1 + fees["buy"])) - 1
    m = filled & np.isfinite(net)
    return pd.DataFrame(
        {"date": df.index[m], "gap_pct": gap[m] * 100, "entry": trig[m], "exit": exit_px[m], "net": net[m]}
    )


def bsjp_trades(df: pd.DataFrame, cfg: dict, fees: dict) -> pd.DataFrame:
    c, h = df["Close"].to_numpy(float), df["High"].to_numpy(float)
    o_next = np.roll(df["Open"].to_numpy(float), -1)
    o_next[-1] = np.nan
    chg = df["chg_pct"].to_numpy(float)
    val = df["avg_val20"].to_numpy(float)
    sig = (
        (c >= float(cfg.get("min_price", 50)))
        & (val >= float(cfg.get("min_avg_value", 5e9)))
        & (chg > float(cfg.get("change_min_pct", 7)))
        & (chg <= float(cfg.get("change_max_pct", 30)))
        & (c < h)
    )
    net = o_next * (1 - fees["sell"]) / (c * (1 + fees["buy"])) - 1
    m = sig & np.isfinite(net)
    return pd.DataFrame({"date": df.index[m], "chg_pct": chg[m], "entry": c[m], "exit": o_next[m], "net": net[m]})


def summarize(trades: pd.DataFrame) -> dict:
    if trades.empty:
        return {"trades": 0}
    n = trades["net"]
    by_year = n.groupby(pd.to_datetime(trades["date"]).dt.year).agg(["size", "mean"])
    days = trades["date"].nunique()
    return {
        "trades": len(n),
        "winrate": float((n > 0).mean() * 100),
        "avg": float(n.mean() * 100),
        "median": float(n.median() * 100),
        "p10": float(n.quantile(0.1) * 100),
        "p90": float(n.quantile(0.9) * 100),
        "per_day": len(n) / days if days else 0.0,
        "by_year": {int(y): (int(r["size"]), float(r["mean"] * 100)) for y, r in by_year.iterrows()},
    }
