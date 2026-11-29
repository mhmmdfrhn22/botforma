"""Ambil data harga saham BEI dari Yahoo Finance (kode .JK)."""

from __future__ import annotations

import logging
import time

import pandas as pd

log = logging.getLogger(__name__)

FIELDS = ["Open", "High", "Low", "Close", "Volume"]


def _clean(df: pd.DataFrame) -> pd.DataFrame:
    if df is None or df.empty:
        return pd.DataFrame(columns=FIELDS)
    df = df[[c for c in FIELDS if c in df.columns]].copy()
    idx = pd.to_datetime(df.index)
    if getattr(idx, "tz", None) is not None:
        idx = idx.tz_convert("Asia/Jakarta").tz_localize(None)
    df.index = idx.normalize()
    df = df[~df.index.duplicated(keep="last")].sort_index()
    df = df.dropna(subset=["Close"])
    df = df[(df["Close"] > 0) & (df["High"] > 0)]
    df["Volume"] = df["Volume"].fillna(0)
    return df


def _split(raw: pd.DataFrame, tickers: list[str]) -> dict[str, pd.DataFrame]:
    out: dict[str, pd.DataFrame] = {}
    if raw is None or raw.empty:
        return out
    if isinstance(raw.columns, pd.MultiIndex):
        lvl0 = set(raw.columns.get_level_values(0))
        for t in tickers:
            sym = f"{t}.JK"
            if sym in lvl0:
                out[t] = _clean(raw[sym])
            else:  # beberapa versi yfinance menaruh field di level 0
                try:
                    out[t] = _clean(raw.xs(sym, axis=1, level=1))
                except KeyError:
                    pass
    elif len(tickers) == 1:
        out[tickers[0]] = _clean(raw)
    return {k: v for k, v in out.items() if not v.empty}


def download(
    tickers: list[str],
    period: str = "1y",
    interval: str = "1d",
    chunk_size: int = 150,
    retries: int = 2,
    pause: float = 1.0,
) -> dict[str, pd.DataFrame]:
    """Download OHLCV untuk banyak saham sekaligus. Return {kode: DataFrame}."""
    import yfinance as yf

    result: dict[str, pd.DataFrame] = {}
    todo = list(tickers)
    for attempt in range(retries + 1):
        missing = []
        for i in range(0, len(todo), chunk_size):
            chunk = todo[i : i + chunk_size]
            syms = [f"{t}.JK" for t in chunk]
            try:
                raw = yf.download(
                    syms,
                    period=period,
                    interval=interval,
                    group_by="ticker",
                    auto_adjust=False,
                    actions=False,
                    threads=True,
                    progress=False,
                )
            except Exception as e:  # noqa: BLE001
                log.warning("Download gagal untuk %d saham: %s", len(chunk), e)
                missing.extend(chunk)
                continue
            got = _split(raw, chunk)
            result.update(got)
            missing.extend(t for t in chunk if t not in got)
            time.sleep(pause)
        if not missing:
            break
        log.info("Percobaan ulang %d saham yang belum terambil (ke-%d)", len(missing), attempt + 1)
        todo = missing
    log.info("Data terambil: %d/%d saham", len(result), len(tickers))
    return result
