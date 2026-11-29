"""Backtest strategi (Gap Down Rebound, BSJP) dan preset skor ke data historis.

Contoh:
  python -m idxbot.backtest                         # 5 tahun, Gap Down Rebound + BSJP
  python -m idxbot.backtest --presets momentum5     # ikut uji preset skor
  python -m idxbot.backtest --telegram

Cara simulasi (pakai data harian):
  - Sinyal muncul di penutupan hari H (skor >= threshold dan lolos filter).
  - Beli di harga OPEN hari H+1. SL dan TP dihitung dari ATR hari H (aturan 'exits' preset).
  - daytrade : keluar di hari yang sama. Kalau LOW <= SL -> rugi di SL (diasumsikan kena duluan),
               kalau HIGH >= TP1 -> untung di TP1, selain itu jual di CLOSE.
  - swing    : sama, tapi dicek tiap hari sampai --hold hari, lalu jual di CLOSE hari terakhir.
  - Fee beli/jual dari settings.yaml ikut dihitung.
  - 'Baseline' = beli SETIAP saham yang lolos filter tanpa melihat skor.
    Kalau preset tidak lebih baik dari baseline, berarti skornya belum memberi keunggulan.
  - 'Top-1/hari' = aturan satu saham per hari: tiap hari ambil sinyal dengan skor tertinggi,
    all-in dengan modal dari settings.yaml (bunga berbunga).
"""

from __future__ import annotations

import argparse
import logging
import sys
from datetime import datetime

import numpy as np
import pandas as pd

from . import config, data, engine, strategies, telegram
from .config import ROOT
from .fmt import pct, rb, rp
from .scoring import Preset, evaluate

log = logging.getLogger("idxbot.backtest")


def _tick(p):
    return np.select([p < 200, p < 500, p < 2000, p < 5000], [1, 2, 5, 10], 25)


def _rdown(p):
    t = _tick(p)
    return np.floor(p / t) * t


def _rup(p):
    t = _tick(p)
    return np.ceil(p / t) * t


def simulate(df: pd.DataFrame, mask: pd.Series, exits: dict, style: str, hold: int, fees: dict) -> pd.DataFrame:
    """Simulasi semua sinyal (mask=True) pada satu saham, tervektorisasi."""
    if not mask.any():
        return pd.DataFrame()
    o1 = df["Open"].shift(-1).to_numpy(float)
    atr = df["atr"].to_numpy(float)
    entry = o1
    sl_atr = float(exits.get("sl_atr", 1.0))
    sl_min = float(exits.get("sl_min_pct", 1.5)) / 100
    sl_max = float(exits.get("sl_max_pct", 6.0)) / 100
    r1 = float((exits.get("tp_r") or [1.5, 3.0])[0])

    dist = np.where(np.isnan(atr), entry * sl_min, sl_atr * atr)
    dist = np.clip(dist, entry * sl_min, entry * sl_max)
    sl = _rdown(entry - dist)
    sl = np.where(sl >= entry, entry - _tick(entry), sl)
    tp = _rup(entry + r1 * (entry - sl))

    n_days = 1 if style == "daytrade" else max(1, hold)
    exit_px = np.full(len(df), np.nan)
    outcome = np.array([""] * len(df), dtype=object)
    done = np.zeros(len(df), dtype=bool)
    lows = df["Low"].to_numpy(float)
    highs = df["High"].to_numpy(float)
    closes = df["Close"].to_numpy(float)
    n = len(df)
    for k in range(n_days):
        idx = np.arange(n) + 1 + k
        valid = idx < n
        lo = np.where(valid, lows[np.minimum(idx, n - 1)], np.nan)
        hi = np.where(valid, highs[np.minimum(idx, n - 1)], np.nan)
        cl = np.where(valid, closes[np.minimum(idx, n - 1)], np.nan)
        hit_sl = ~done & valid & (lo <= sl)
        exit_px[hit_sl] = sl[hit_sl]
        outcome[hit_sl] = "SL"
        done |= hit_sl
        hit_tp = ~done & valid & (hi >= tp)
        exit_px[hit_tp] = tp[hit_tp]
        outcome[hit_tp] = "TP"
        done |= hit_tp
        if k == n_days - 1:
            timeout = ~done & valid
            exit_px[timeout] = cl[timeout]
            outcome[timeout] = "CLOSE"
            done |= timeout

    m = mask.to_numpy() & done & ~np.isnan(entry) & (entry > 0)
    if not m.any():
        return pd.DataFrame()
    gross = exit_px[m] / entry[m] - 1
    net = exit_px[m] * (1 - fees["sell"]) / (entry[m] * (1 + fees["buy"])) - 1
    dates = df.index.to_numpy()
    entry_dates = np.array([dates[i + 1] for i in np.where(m)[0]])
    return pd.DataFrame(
        {
            "signal_date": dates[m],
            "entry_date": entry_dates,
            "entry": entry[m],
            "sl": sl[m],
            "tp": tp[m],
            "exit": exit_px[m],
            "outcome": outcome[m],
            "gross": gross,
            "net": net,
        }
    )


def stats(tr: pd.DataFrame) -> dict:
    if tr.empty:
        return {"trades": 0}
    net = tr["net"]
    pos, neg = net[net > 0], net[net <= 0]
    days = tr["entry_date"].nunique()
    return {
        "trades": len(tr),
        "winrate": (net > 0).mean() * 100,
        "avg": net.mean() * 100,
        "median": net.median() * 100,
        "avg_win": pos.mean() * 100 if len(pos) else 0.0,
        "avg_loss": neg.mean() * 100 if len(neg) else 0.0,
        "pf": pos.sum() / abs(neg.sum()) if neg.sum() != 0 else float("inf"),
        "tp_rate": (tr["outcome"] == "TP").mean() * 100,
        "sl_rate": (tr["outcome"] == "SL").mean() * 100,
        "per_day": len(tr) / days if days else 0,
    }


def top1(tr: pd.DataFrame, capital: float) -> dict:
    if tr.empty:
        return {"days": 0}
    pick = tr.sort_values(["entry_date", "score", "vol_pace"], ascending=[True, False, False]).groupby("entry_date").head(1)
    eq = capital * (1 + pick["net"]).cumprod()
    peak = eq.cummax()
    dd = ((eq / peak) - 1).min() * 100
    return {
        "days": len(pick),
        "winrate": (pick["net"] > 0).mean() * 100,
        "avg": pick["net"].mean() * 100,
        "final": float(eq.iloc[-1]),
        "max_dd": float(dd),
    }


def _row(name: str, s: dict) -> str:
    if not s.get("trades"):
        return f"| {name} | 0 | - | - | - | - | - |"
    pf = "∞" if s["pf"] == float("inf") else f"{s['pf']:.2f}".replace(".", ",")
    return (
        f"| {name} | {s['trades']} | {pct(s['winrate'], sign=False)} | {pct(s['avg'], 2)} | "
        f"{pf} | {pct(s['tp_rate'], 0, sign=False)} / {pct(s['sl_rate'], 0, sign=False)} | "
        + f"{s['per_day']:.1f}".replace(".", ",")
        + " |"
    )


def run_preset(prepared: dict, p: Preset, style: str, hold: int, fees: dict, capital: float) -> tuple[str, dict]:
    trades, base = [], []
    lo = p.buy - 2
    for t, df in prepared.items():
        ev = evaluate(df, p)
        cand = ev["pass"] & (ev["score"] >= lo)
        tr = simulate(df, cand, p.exits, style, hold, fees)
        if not tr.empty:
            sc = ev.loc[tr["signal_date"], "score"].to_numpy()
            vp = df.loc[tr["signal_date"], "vol_pace"].fillna(0).to_numpy()
            tr = tr.assign(ticker=t, score=sc, vol_pace=vp)
            trades.append(tr)
        b = simulate(df, ev["pass"], p.exits, style, hold, fees)
        if not b.empty:
            base.append(b)
    allt = pd.concat(trades, ignore_index=True) if trades else pd.DataFrame()
    bt = pd.concat(base, ignore_index=True) if base else pd.DataFrame()

    lines = [
        f"### {p.label} (`{p.key}`), threshold BUY sekarang: {p.buy:g}",
        "",
        "| Skor ≥ | Transaksi | Winrate | Rata2 net/trade | Profit factor | TP / SL | Sinyal/hari |",
        "|---|---|---|---|---|---|---|",
        _row("Baseline (semua lolos filter)", stats(bt)),
    ]
    best = None
    for th in [p.buy - 2, p.buy - 1, p.buy, p.buy + 1, p.buy + 2]:
        sub = allt[allt["score"] >= th] if not allt.empty else allt
        s = stats(sub)
        mark = " ← sekarang" if th == p.buy else ""
        lines.append(_row(f"{th:g}{mark}", s))
        if s.get("trades", 0) >= 30 and (best is None or s["avg"] > best[1]["avg"]):
            best = (th, s)
    cur = allt[allt["score"] >= p.buy] if not allt.empty else allt
    t1 = top1(cur, capital)
    lines.append("")
    if t1.get("days"):
        lines.append(
            f"**Aturan 1 saham/hari, all-in dari {rb(capital)}:** {t1['days']} hari transaksi, "
            f"winrate {pct(t1['winrate'], sign=False)}, rata2 {pct(t1['avg'], 2)}/hari, "
            f"modal akhir Rp{rp(t1['final'])}, drawdown terdalam {pct(t1['max_dd'])}."
        )
    if best:
        lines.append(f"Threshold dengan rata2 net terbaik (min. 30 transaksi): **{best[0]:g}**.")
    summary = {"preset": p.key, "best_threshold": best[0] if best else None, "top1": t1, "current": stats(cur), "baseline": stats(bt)}
    if not allt.empty:
        allt.assign(preset=p.key).to_csv(ROOT / "output" / f"bt_trades_{p.key}_{style}.csv", index=False)
    return "\n".join(lines), summary


def strategy_block(name: str, cfg: dict, trades: pd.DataFrame) -> tuple[str, dict]:
    s = strategies.summarize(trades)
    if not s.get("trades"):
        return f"### {name}\n\nTidak ada transaksi.", s
    years = " · ".join(f"{y}: {pct(m, 2)} ({n})" for y, (n, m) in s["by_year"].items())
    text = "\n".join(
        [
            f"### {name}",
            "",
            f"- Transaksi: {s['trades']} (rata2 {s['per_day']:.1f} per hari yang ada sinyal)".replace(".", ",", 1),
            f"- Winrate: {pct(s['winrate'], sign=False)}",
            f"- Rata2 net per transaksi: **{pct(s['avg'], 2)}** · median {pct(s['median'], 2)}",
            f"- 10% transaksi terburuk ≤ {pct(s['p10'], 1)} · 10% terbaik ≥ {pct(s['p90'], 1)}",
            f"- Per tahun (rata2 net, jumlah transaksi): {years}",
        ]
    )
    return text, s


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Backtest IDX Signal Bot")
    ap.add_argument("--period", default="5y")
    ap.add_argument("--style", default="daytrade", choices=["daytrade", "swing"], help="(preset skor) gaya keluar")
    ap.add_argument("--hold", type=int, default=5, help="(preset skor) maks hari tahan untuk gaya swing")
    ap.add_argument("--presets", help="preset skor yang ikut diuji, dipisah koma (default: yang aktif di settings)")
    ap.add_argument("--tickers")
    ap.add_argument("--telegram", action="store_true", help="kirim ringkasan ke Telegram")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    st = config.settings()
    strat = config.strategies()
    fees = st.get("fees", {"buy": 0.0015, "sell": 0.0025})
    capital = float(st.get("capital", 2_500_000))
    enabled = args.presets.split(",") if args.presets else (st.get("presets_enabled") or [])
    presets = config.presets(enabled) if enabled else []
    tickers = [t.strip().upper() for t in args.tickers.split(",")] if args.tickers else config.tickers()

    raw = data.download(tickers, period=args.period, chunk_size=int(st.get("data", {}).get("chunk_size", 150)))
    prepared = engine.prepare(raw)
    (ROOT / "output").mkdir(exist_ok=True)

    start = min((d.index[0] for d in prepared.values()), default=None)
    end = max((d.index[-1] for d in prepared.values()), default=None)
    head = [
        "# Hasil backtest",
        f"Data {len(prepared)} saham, {start:%d %b %Y} s/d {end:%d %b %Y}. "
        f"Fee beli {pct(fees['buy']*100, 2, sign=False)}, jual {pct(fees['sell']*100, 2, sign=False)}."
        if start is not None
        else "",
        "",
        "## Strategi utama",
        "",
    ]
    blocks, strat_sum = [], []
    for key, fn in (("gap_rebound", strategies.gap_trades), ("bsjp", strategies.bsjp_trades)):
        cfg = strat.get(key) or {}
        if not cfg.get("enabled", True):
            continue
        tr = [fn(df, cfg, fees).assign(ticker=t) for t, df in prepared.items()]
        tr = pd.concat([x for x in tr if not x.empty], ignore_index=True) if tr else pd.DataFrame()
        if not tr.empty:
            tr.to_csv(ROOT / "output" / f"bt_trades_{key}.csv", index=False)
        text, s = strategy_block(cfg.get("label", key), cfg, tr)
        if key == "gap_rebound" and s.get("trades"):
            sens = []
            for k in (1, 2, 3, 5):
                c2 = {**cfg, "trigger_pct": k}
                t2 = [fn(df, c2, fees) for df in prepared.values()]
                t2 = pd.concat([x for x in t2 if not x.empty], ignore_index=True)
                s2 = strategies.summarize(t2)
                sens.append((k, s2))
            text += "\n- Kalau belinya telat (data bot delay): " + " · ".join(
                f"open+{k}%: {pct(s2.get('avg', 0), 2)}" for k, s2 in sens
            )
            s["sens"] = sens
        blocks.append(text)
        strat_sum.append((cfg.get("label", key), s))

    preset_sum = []
    if presets:
        blocks.append(f"## Preset skor ({args.style}{', tahan ≤' + str(args.hold) + ' hari' if args.style == 'swing' else ''})")
        for p in presets:
            log.info("Backtest %s ...", p.key)
            text, s = run_preset(prepared, p, args.style, args.hold, fees, capital)
            blocks.append(text)
            preset_sum.append((p, s))

    report_md = "\n".join(head) + "\n\n".join(blocks) + "\n"
    out = ROOT / "output" / f"backtest_{datetime.now():%Y%m%d_%H%M}.md"
    out.write_text(report_md, encoding="utf-8")
    print(report_md)
    print(f"Laporan tersimpan: {out}")

    if args.telegram:
        lines = [f"🧪 <b>Backtest</b> · {len(prepared)} saham · {start:%Y}–{end:%Y}" if start is not None else "🧪 <b>Backtest</b>"]
        for label, s in strat_sum:
            if not s.get("trades"):
                lines.append(f"<b>{label}</b>: tidak ada transaksi.")
                continue
            yrs = " · ".join(f"{y}: {pct(m, 1)}" for y, (n, m) in s["by_year"].items())
            lines.append(
                f"<b>{label}</b>: {s['trades']} trade, menang {pct(s['winrate'], 0, sign=False)}, "
                f"rata2 <b>{pct(s['avg'], 2)}</b>/trade (median {pct(s['median'], 2)})\nPer tahun: {yrs}"
                + (
                    "\nKalau beli telat: " + " · ".join(f"open+{k}%: {pct(x.get('avg', 0), 1)}" for k, x in s["sens"])
                    if s.get("sens")
                    else ""
                )
            )
        for p, s in preset_sum:
            c, b = s["current"], s["baseline"]
            if c.get("trades"):
                lines.append(
                    f"<b>{p.label}</b> (skor ≥{p.buy:g}): {c['trades']} trade, menang {pct(c['winrate'], 0, sign=False)}, "
                    f"rata2 {pct(c['avg'], 2)}/trade vs baseline {pct(b.get('avg', 0), 2)}"
                )
        lines.append("<i>Net = setelah fee beli 0,15% + jual 0,25%.</i>")
        telegram.send("\n\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
