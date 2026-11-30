"""Titik masuk utama.

Mode (jam WIB, dijadwalkan di .github/workflows/signals.yml):
  premarket  08.30          daftar BSJP kemarin yang dijual di pembukaan + status portofolio
  intraday   09.05–14.05    sinyal Gap Down Rebound (sampai jam 'until') + alert portofolio
  bsjp       15.40          kandidat BSJP + pengingat jual posisi Gap Down
  close      16.15          rekap hasil sinyal hari ini
  scan       manual         cetak semua sinyal ke layar

Contoh:
  python -m idxbot.run --mode intraday --force --dry-run
  python -m idxbot.run --mode scan --tickers BUMI,DEWA,ANTM --force
"""

from __future__ import annotations

import argparse
import logging
import sys
from collections import Counter
from datetime import datetime

import pandas as pd

from . import config, data, engine, portfolio, report, session, strategies, telegram
from .config import ROOT
from .state import State

log = logging.getLogger("idxbot")
MODES = ["intraday", "premarket", "bsjp", "close", "scan"]


def _breadth(prepared, rows, presets) -> dict:
    up = sum(1 for d in prepared.values() if d["chg_pct"].iloc[-1] > 0)
    down = sum(1 for d in prepared.values() if d["chg_pct"].iloc[-1] < 0)
    buys = Counter(r["preset"] for r in rows if r["signal"] == "BUY")
    return {"up": up, "down": down, "n": len(prepared), "buys": {p.label: buys.get(p.key, 0) for p in presets}}


def _before(now: datetime, hhmm: str) -> bool:
    h, m = (int(x) for x in str(hhmm).split(":"))
    return (now.hour, now.minute) <= (h, m)


def _minus_one(hhmm: str) -> str:
    h, m = (int(x) for x in str(hhmm).split(":"))
    t = h * 60 + m - 1
    return f"{t // 60:02d}:{t % 60:02d}"


def _bsjp_yesterday_results(prepared, cfg, capital, fees) -> list[dict]:
    """Sinyal BSJP kemarin (baris -2) dan hasilnya kalau dijual di open hari ini (baris -1)."""
    out = []
    for r in strategies.bsjp_signals(prepared, cfg, capital, fees["buy"], i=-2):
        o = float(prepared[r["ticker"]]["Open"].iloc[-1])
        res = (o * (1 - fees["sell"]) / (r["price"] * (1 + fees["buy"])) - 1) * 100
        out.append({**r, "open_next": o, "result": res})
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="IDX Signal Bot")
    ap.add_argument("--mode", default="intraday", choices=MODES)
    ap.add_argument("--force", action="store_true", help="tetap jalan walau di luar jam bursa / hari libur")
    ap.add_argument("--dry-run", action="store_true", help="cetak pesan, jangan kirim ke Telegram")
    ap.add_argument("--tickers", help="daftar kode dipisah koma (default: config/tickers.txt)")
    ap.add_argument("--presets", help="preset skor dipisah koma (default: settings.presets_enabled)")
    ap.add_argument("--top", type=int, help="jumlah kandidat per preset")
    args = ap.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    st = config.settings()
    strat = config.strategies()
    gcfg = strat.get("gap_rebound", {}) or {}
    bcfg = strat.get("bsjp", {}) or {}
    sess_cfg = st.get("session")
    now = session.now_wib()
    today = now.date().isoformat()
    fees = st.get("fees", {"buy": 0.0015, "sell": 0.0025})
    capital = float(st.get("capital", 2_500_000))
    risk = float(st.get("risk_per_trade", 50_000))

    if today in {str(h) for h in st.get("holidays", []) or []} and not args.force:
        log.info("Hari libur bursa (%s), tidak ada scan.", today)
        return 0
    if args.mode == "intraday" and not args.force and not session.is_open(now, sess_cfg):
        log.info("Di luar jam bursa (%s WIB), tidak ada scan.", now.strftime("%a %H:%M"))
        return 0
    # Jadwal GitHub bisa telat berjam-jam. Pesan yang terikat jam tidak dikirim kalau sudah basi.
    win = (st.get("windows") or {}).get(args.mode)
    if win and not args.force:
        lo, hi = win
        if not (_before(now, hi) and not _before(now, _minus_one(lo))):
            log.info("Mode %s hanya dikirim %s–%s WIB (sekarang %s), dilewati.", args.mode, lo, hi, now.strftime("%H:%M"))
            return 0
    once_a_day = args.mode in ("premarket", "bsjp", "close")
    if once_a_day and not args.force and not args.dry_run and State(today).already("sent", args.mode, now):
        log.info("Pesan %s hari ini sudah terkirim, dilewati.", args.mode)
        return 0

    enabled = args.presets.split(",") if args.presets else (st.get("presets_enabled") or [])
    presets = config.presets(enabled) if enabled else []
    tickers = (
        [t.strip().upper() for t in args.tickers.split(",")]
        if args.tickers
        else config.tickers(st.get("data", {}).get("tickers_file"))
    )
    positions = config.portfolio()
    universe = sorted(set(tickers) | {str(p["ticker"]).upper() for p in positions})

    dcfg = st.get("data", {})
    raw = data.download(universe, period=dcfg.get("period", "1y"), chunk_size=int(dcfg.get("chunk_size", 150)))
    if not raw:
        log.error("Tidak ada data yang berhasil diambil dari Yahoo.")
        return 1

    latest = Counter(df.index[-1].date().isoformat() for df in raw.values() if len(df)).most_common(1)[0][0]
    has_today = latest == today
    if args.mode in ("intraday", "bsjp", "close") and not has_today and not args.force:
        log.info("Belum ada candle hari ini (data terakhir %s). Kemungkinan libur / data belum masuk.", latest)
        return 0

    live = args.mode in ("intraday", "bsjp") and has_today
    prepared = engine.prepare(raw, live_fraction=session.fraction_elapsed(now, sess_cfg) if live else None)
    rows = engine.scan(prepared, presets) if presets else []

    out_dir = ROOT / "output"
    out_dir.mkdir(exist_ok=True)
    if rows:
        engine.to_frame(rows).to_csv(out_dir / f"signals_{args.mode}_{now:%Y%m%d_%H%M}.csv", index=False)

    al = st.get("alerts", {})
    margin = float(al.get("min_score_margin", 0))
    top_n = args.top or int(al.get("summary_top", 8))
    gap_on, bsjp_on = gcfg.get("enabled", True), bcfg.get("enabled", True)

    if args.mode == "scan":
        if gap_on:
            g = strategies.gap_signals(prepared, gcfg, capital, risk, fees["buy"])
            print(f"\n== {gcfg.get('label', 'Gap Down Rebound')} (berdasarkan bar terakhir) ==")
            print(pd.DataFrame(g)[["ticker", "prev_close", "open", "gap_pct", "trigger", "max_entry", "sl", "price", "triggered", "too_late"]].to_string(index=False) if g else "tidak ada")
        if bsjp_on:
            b = strategies.bsjp_signals(prepared, bcfg, capital, fees["buy"])
            print(f"\n== {bcfg.get('label', 'BSJP')} (berdasarkan bar terakhir) ==")
            print(pd.DataFrame(b)[["ticker", "price", "chg_pct", "high", "avg_val20", "allin"]].to_string(index=False) if b else "tidak ada")
        if rows:
            cols = ["ticker", "preset", "signal", "score", "max_score", "price", "chg_pct", "entry", "sl", "tp1"]
            frame = engine.to_frame(rows)
            view = frame[frame["signal"] == "BUY"].sort_values(["preset", "score"], ascending=[True, False])
            print("\n== Preset skor ==")
            print(view[cols].groupby("preset").head(top_n).to_string(index=False) if len(view) else "Tidak ada sinyal BUY.")
        return 0

    state = State(today)
    pos_alerts, pos_status = portfolio.check(positions, prepared)
    new_pos = [(k, txt) for k, txt in pos_alerts if not state.already("positions", k, now)]
    for k, _ in new_pos:
        state.mark("positions", k, now)
    pos_block = ("<b>━━ Alert Portofolio ━━</b>\n" + "\n".join(t for _, t in new_pos)) if new_pos else ""

    def preset_summary(title: str, note: str) -> str:
        if not presets:
            return ""
        sections = [(p, engine.top_buys(rows, p.key, top_n, margin, p.buy)) for p in presets]
        return report.summary_message(title, now, sections, st, breadth=_breadth(prepared, rows, presets), note=note)

    msgs: list[str] = []
    if args.mode == "intraday":
        if gap_on and (args.force or _before(now, gcfg.get("until", "10:00"))):
            all_gap = strategies.gap_signals(prepared, gcfg, capital, risk, fees["buy"])
            fresh = [r for r in all_gap if not state.already("gap", r["ticker"], now)][: int(gcfg.get("max_alerts", 6))]
            for r in fresh:
                state.mark("gap", r["ticker"], now)
            if fresh:
                msgs.append(report.gap_message(now, fresh, gcfg))
            elif not all_gap and has_today and not state.already("sent", "gap_none", now):
                # harga open sudah pasti, jadi kalau kosong sekarang, hari ini memang tidak ada sinyal
                msgs.append(report.gap_none_message(now, gcfg))
                state.mark("sent", "gap_none", now)
        if presets:
            realert = int(al.get("realert_after_minutes", 0))
            sections = []
            for p in presets:
                fresh_p = [
                    r
                    for r in engine.top_buys(rows, p.key, n=999, margin=margin, threshold=p.buy)
                    if not state.already("alerted", f"{p.key}:{r['ticker']}", now, realert)
                ][: int(al.get("max_per_run", 6))]
                for r in fresh_p:
                    state.mark("alerted", f"{p.key}:{r['ticker']}", now)
                sections.append((p, fresh_p))
            if any(items for _, items in sections):
                msgs.append(report.intraday_message(now, sections, st))
        if pos_block:
            msgs.append(pos_block)

    elif args.mode == "bsjp":
        items = strategies.bsjp_signals(prepared, bcfg, capital, fees["buy"])[: int(bcfg.get("max_alerts", 8))] if bsjp_on else []
        gap_open = [r for r in strategies.gap_signals(prepared, gcfg, capital, risk, fees["buy"]) if r["triggered"]] if gap_on else []
        if bsjp_on or gap_open:
            msgs.append(report.bsjp_message(now, items, gap_open, bcfg))
        if pos_block:
            msgs.append(pos_block)

    elif args.mode == "premarket":
        idx = -2 if has_today else -1  # pagi hari bar terakhir = kemarin
        sells = strategies.bsjp_signals(prepared, bcfg, capital, fees["buy"], i=idx) if bsjp_on else []
        watch = strategies.gap_watchlist(prepared, gcfg, i=idx) if gap_on else []
        msgs.append(report.morning_message(now, sells, latest, pos_status, gcfg if gap_on else None, watch))
        extra = preset_summary("📋 <b>Watchlist preset skor</b>", f"Berdasarkan penutupan {latest}.")
        if extra:
            msgs.append(extra)
        if pos_block:
            msgs.append(pos_block)

    elif args.mode == "close":
        gap_today = strategies.gap_signals(prepared, gcfg, capital, risk, fees["buy"]) if gap_on else []
        results = [strategies.gap_result(r, fees) for r in gap_today]
        bsjp_y = _bsjp_yesterday_results(prepared, bcfg, capital, fees) if bsjp_on else []
        msgs.append(report.close_message(now, gap_today, results, bsjp_y, pos_status))
        extra = preset_summary("📋 <b>Preset skor (untuk besok)</b>", "Berdasarkan penutupan hari ini.")
        if extra:
            msgs.append(extra)
        if pos_block:
            msgs.append(pos_block)

    if msgs:
        telegram.send("\n\n".join(msgs), dry_run=args.dry_run)
        if once_a_day:
            state.mark("sent", args.mode, now)
    else:
        log.info("Tidak ada sinyal baru di run ini.")
    state.save()
    return 0


if __name__ == "__main__":
    sys.exit(main())
