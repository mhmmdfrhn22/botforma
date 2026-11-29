"""Titik masuk utama.

Contoh:
  python -m idxbot.run --mode intraday            # dipanggil GitHub Actions tiap 15 menit
  python -m idxbot.run --mode premarket           # ringkasan 08.30 WIB
  python -m idxbot.run --mode close               # ringkasan 16.15 WIB
  python -m idxbot.run --mode scan --tickers BBCA,BMRI,BYAN   # cek manual di laptop
  python -m idxbot.run --mode intraday --force --dry-run      # uji tanpa kirim Telegram
"""

from __future__ import annotations

import argparse
import logging
import sys
from collections import Counter

from . import config, data, engine, portfolio, report, session, telegram
from .config import ROOT
from .state import State

log = logging.getLogger("idxbot")


def _breadth(prepared, rows, presets) -> dict:
    up = sum(1 for d in prepared.values() if d["chg_pct"].iloc[-1] > 0)
    down = sum(1 for d in prepared.values() if d["chg_pct"].iloc[-1] < 0)
    buys = Counter(r["preset"] for r in rows if r["signal"] == "BUY")
    return {"up": up, "down": down, "n": len(prepared), "buys": {p.label: buys.get(p.key, 0) for p in presets}}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="IDX Signal Bot")
    ap.add_argument("--mode", default="intraday", choices=["intraday", "premarket", "close", "scan"])
    ap.add_argument("--force", action="store_true", help="tetap jalan walau di luar jam bursa")
    ap.add_argument("--dry-run", action="store_true", help="cetak pesan, jangan kirim ke Telegram")
    ap.add_argument("--tickers", help="daftar kode dipisah koma (default: config/tickers.txt)")
    ap.add_argument("--presets", help="daftar preset dipisah koma (default: settings.presets_enabled)")
    ap.add_argument("--top", type=int, help="jumlah kandidat per preset")
    args = ap.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    st = config.settings()
    sess_cfg = st.get("session")
    now = session.now_wib()
    today = now.date().isoformat()

    if today in {str(h) for h in st.get("holidays", []) or []} and not args.force:
        log.info("Hari libur bursa (%s), tidak ada scan.", today)
        return 0

    if args.mode == "intraday" and not args.force:
        if not session.is_open(now, sess_cfg):
            log.info("Di luar jam bursa (%s WIB), tidak ada scan.", now.strftime("%a %H:%M"))
            return 0

    presets = config.presets(args.presets.split(",") if args.presets else st.get("presets_enabled"))
    tickers = (
        [t.strip().upper() for t in args.tickers.split(",")]
        if args.tickers
        else config.tickers(st.get("data", {}).get("tickers_file"))
    )
    positions = config.portfolio()
    held = {str(p["ticker"]).upper() for p in positions}
    universe = sorted(set(tickers) | held)

    dcfg = st.get("data", {})
    raw = data.download(universe, period=dcfg.get("period", "1y"), chunk_size=int(dcfg.get("chunk_size", 150)))
    if not raw:
        log.error("Tidak ada data yang berhasil diambil dari Yahoo.")
        return 1

    last_dates = Counter(df.index[-1].date().isoformat() for df in raw.values() if len(df))
    latest = last_dates.most_common(1)[0][0]
    live = args.mode == "intraday" and latest == today
    if args.mode in ("intraday", "close") and latest != today and not args.force:
        log.info("Belum ada candle hari ini (data terakhir %s). Kemungkinan libur, tidak ada scan.", latest)
        return 0

    frac = session.fraction_elapsed(now, sess_cfg) if live else None
    prepared = engine.prepare(raw, live_fraction=frac)
    rows = engine.scan(prepared, presets)

    out_dir = ROOT / "output"
    out_dir.mkdir(exist_ok=True)
    frame = engine.to_frame(rows)
    frame.to_csv(out_dir / f"signals_{args.mode}_{now:%Y%m%d_%H%M}.csv", index=False)

    al = st.get("alerts", {})
    margin = float(al.get("min_score_margin", 0))
    top_n = args.top or int(al.get("summary_top", 8))

    if args.mode == "scan":
        cols = ["ticker", "preset", "signal", "score", "max_score", "price", "chg_pct", "vol_pace", "rsi", "entry", "sl", "tp1"]
        view = frame[frame["signal"] == "BUY"].sort_values(["preset", "score"], ascending=[True, False])
        print(view[cols].groupby("preset").head(top_n).to_string(index=False) if len(view) else "Tidak ada sinyal BUY.")
        if args.tickers:
            print("\nDetail saham yang diminta:")
            print(frame[cols].to_string(index=False))
        return 0

    state = State(today)
    pos_alerts, pos_status = portfolio.check(positions, prepared)

    if args.mode == "intraday":
        realert = int(al.get("realert_after_minutes", 0))
        sections = []
        for p in presets:
            fresh = []
            for r in engine.top_buys(rows, p.key, n=999, margin=margin, threshold=p.buy):
                key = f"{p.key}:{r['ticker']}"
                if not state.already("alerted", key, now, realert):
                    fresh.append(r)
            fresh = fresh[: int(al.get("max_per_run", 6))]
            for r in fresh:
                state.mark("alerted", f"{p.key}:{r['ticker']}", now)
            sections.append((p, fresh))

        new_pos = [(k, txt) for k, txt in pos_alerts if not state.already("positions", k, now)]
        for k, _ in new_pos:
            state.mark("positions", k, now)

        msgs = []
        if any(items for _, items in sections):
            msgs.append(report.intraday_message(now, sections, st))
        if new_pos:
            msgs.append("<b>━━ Alert Portofolio ━━</b>\n" + "\n".join(t for _, t in new_pos))
        if msgs:
            telegram.send("\n\n".join(msgs), dry_run=args.dry_run)
        else:
            log.info("Tidak ada sinyal baru di run ini.")
    else:
        sections = [(p, engine.top_buys(rows, p.key, top_n, margin, p.buy)) for p in presets]
        if args.mode == "premarket":
            title = "🌅 <b>Watchlist hari ini</b>"
            note = f"Berdasarkan penutupan {latest}. Konfirmasi setelah 09.15, jangan kejar gap up."
        else:
            title = "🌇 <b>Ringkasan penutupan</b>"
            note = "Kandidat untuk besok. Sinyal intraday akan dikirim otomatis saat bursa buka."
        msg = report.summary_message(
            title, now, sections, st, breadth=_breadth(prepared, rows, presets), holdings=pos_status, note=note
        )
        new_pos = [(k, txt) for k, txt in pos_alerts if not state.already("positions", k, now)]
        for k, _ in new_pos:
            state.mark("positions", k, now)
        if new_pos:
            msg += "\n\n<b>━━ Alert Portofolio ━━</b>\n" + "\n".join(t for _, t in new_pos)
        telegram.send(msg, dry_run=args.dry_run)

    state.save()
    return 0


if __name__ == "__main__":
    sys.exit(main())
