"""Menjalankan semua preset ke semua saham."""

from __future__ import annotations

import logging

import pandas as pd

from . import indicators
from .scoring import Preset, evaluate, summarize_row

log = logging.getLogger(__name__)
MIN_BARS = 60


def prepare(data: dict[str, pd.DataFrame], live_fraction: float | None = None) -> dict[str, pd.DataFrame]:
    out = {}
    for t, df in data.items():
        if len(df) < MIN_BARS:
            continue
        try:
            d = indicators.compute(df)
            if live_fraction is not None:
                d = indicators.apply_live_pace(d, live_fraction)
            out[t] = d
        except Exception as e:  # noqa: BLE001
            log.warning("Gagal hitung indikator %s: %s", t, e)
    return out


def scan(prepared: dict[str, pd.DataFrame], presets: list[Preset]) -> list[dict]:
    rows = []
    for t, df in prepared.items():
        for p in presets:
            try:
                ev = evaluate(df, p)
                rows.append(summarize_row(t, df, ev, p))
            except Exception as e:  # noqa: BLE001
                log.warning("Gagal skor %s/%s: %s", t, p.key, e)
    return rows


def top_buys(rows: list[dict], preset_key: str, n: int, margin: float = 0.0, threshold: float = 0.0) -> list[dict]:
    sel = [
        r
        for r in rows
        if r["preset"] == preset_key and r["signal"] == "BUY" and r["score"] >= threshold + margin
    ]
    sel.sort(key=lambda r: (r["score"], r["vol_pace"] if r["vol_pace"] == r["vol_pace"] else 0), reverse=True)
    return sel[:n]


def to_frame(rows: list[dict]) -> pd.DataFrame:
    recs = []
    for r in rows:
        lv = r["levels"]
        recs.append(
            {
                "ticker": r["ticker"],
                "preset": r["preset"],
                "date": r["date"],
                "signal": r["signal"],
                "score": r["score"],
                "max_score": r["max_score"],
                "passed_filter": r["passed"],
                "price": r["price"],
                "chg_pct": round(r["chg_pct"], 2),
                "vol_pace": round(r["vol_pace"], 2) if r["vol_pace"] == r["vol_pace"] else None,
                "atr_pct": round(r["atr_pct"], 2) if r["atr_pct"] == r["atr_pct"] else None,
                "rsi": round(r["rsi"], 1) if r["rsi"] == r["rsi"] else None,
                "avg_val20": r["avg_val20"],
                "entry": lv.entry,
                "sl": lv.sl,
                "tp1": lv.tp1,
                "tp2": lv.tp2,
            }
        )
    return pd.DataFrame(recs)
