"""Pantau saham yang sedang dipegang: SL, TP, tren patah, balik modal."""

from __future__ import annotations

import pandas as pd

from .fmt import pct, rb, rp


def check(positions: list[dict], prepared: dict[str, pd.DataFrame]) -> tuple[list[tuple[str, str]], list[str]]:
    """Return (alerts, status_lines). alerts = [(kunci_unik, teks)]."""
    alerts: list[tuple[str, str]] = []
    status: list[str] = []
    for pos in positions:
        t = str(pos.get("ticker", "")).upper().replace(".JK", "")
        df = prepared.get(t)
        if df is None or df.empty:
            status.append(f"{t}: data tidak tersedia")
            continue
        last = df.iloc[-1]
        prev = df.iloc[-2] if len(df) > 1 else last
        px = float(last["Close"])
        avg = float(pos.get("avg_price") or 0)
        lots = int(pos.get("lots") or 0)
        sl, tp = pos.get("sl"), pos.get("tp")

        pl_pct = (px / avg - 1) * 100 if avg else float("nan")
        pl_rp = (px - avg) * lots * 100 if avg else float("nan")
        e20 = last.get("ema20")
        trend = "di atas EMA20" if pd.notna(e20) and px > e20 else "di bawah EMA20"
        status.append(
            f"<b>{t}</b> {rp(px)} ({pct(last.get('chg_pct'))}) · P/L {pct(pl_pct)} ({rb(pl_rp) if pl_rp >= 0 else '−' + rb(-pl_rp)})"
            f" · {trend} ({rp(e20)})"
        )

        if sl and px <= float(sl):
            alerts.append((f"{t}:sl", f"🔴 <b>SELL {t}</b>: kena SL {rp(sl)} (harga {rp(px)}, P/L {pct(pl_pct)})"))
        if tp and px >= float(tp):
            alerts.append((f"{t}:tp", f"🎯 <b>SELL {t}</b>: kena target {rp(tp)} (harga {rp(px)}, P/L {pct(pl_pct)})"))
        crossed_down = (
            pd.notna(e20)
            and pd.notna(prev.get("ema20"))
            and px < e20
            and float(prev["Close"]) >= float(prev["ema20"])
        )
        if crossed_down and float(last.get("macd_hist", 0) or 0) < 0:
            alerts.append(
                (f"{t}:trend", f"🟠 <b>{t}</b>: tren patah, harga turun ke bawah EMA20 {rp(e20)} dan MACD negatif. Pertimbangkan SELL/kurangi.")
            )
        if avg and px >= avg and float(prev["Close"]) < avg:
            alerts.append((f"{t}:bep", f"💰 <b>{t}</b> balik modal: {rp(px)} ≥ harga rata-rata {rp(avg)}"))
    return alerts, status
