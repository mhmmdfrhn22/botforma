"""Menyusun pesan Telegram (HTML)."""

from __future__ import annotations

from datetime import datetime
from html import escape

from .fmt import big, pct, rb, rp
from .scoring import position_size

ICON = {"+": "✅", "-": "⚠️", "·": "⚪"}
HARI = ["Sen", "Sel", "Rab", "Kam", "Jum", "Sab", "Min"]
BULAN = ["", "Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des"]


def tanggal(dt: datetime) -> str:
    return f"{HARI[dt.weekday()]} {dt.day} {BULAN[dt.month]}"


def _score(r: dict) -> str:
    s = f"{r['score']:g}".replace(".", ",")
    return f"skor {s}/{r['max_score']:g}"


def buy_block(r: dict, settings: dict) -> str:
    lv = r["levels"]
    ps = position_size(lv, settings.get("capital", 2_500_000), settings.get("risk_per_trade", 50_000))
    reasons = " · ".join(f"{ICON[m]} {escape(t)}" for m, t in r["reasons"] if m != "·")
    lot = (
        f"Lot {ps['lots']} (risiko {rb(ps['risk'])})"
        if ps["lots"] > 0
        else "Lot 0: SL terlalu jauh untuk batas risiko"
    )
    if ps["lots_allin"] != ps["lots"]:
        lot += f" · all-in {ps['lots_allin']} lot (risiko {rb(ps['risk_allin'])})"
    return (
        f"🟢 <b>{r['ticker']}</b> {rp(r['price'])} ({pct(r['chg_pct'])}) · {_score(r)}\n"
        f"Entry {rp(lv.entry)} · SL {rp(lv.sl)} ({pct(lv.sl_pct)})\n"
        f"TP1 {rp(lv.tp1)} ({pct(lv.tp1_pct)}) · TP2 {rp(lv.tp2)} ({pct(lv.tp2_pct)})\n"
        f"{lot}\n"
        f"{reasons}\n"
        f"<i>Transaksi rata2 {big(r['avg_val20'])}/hari · ATR {pct(r['atr_pct'], sign=False)}</i>"
    )


def compact_line(i: int, r: dict, settings: dict) -> str:
    lv = r["levels"]
    ps = position_size(lv, settings.get("capital", 2_500_000), settings.get("risk_per_trade", 50_000))
    return (
        f"{i}. <b>{r['ticker']}</b> {rp(r['price'])} ({pct(r['chg_pct'])}) · {_score(r)}\n"
        f"    SL {rp(lv.sl)} · TP1 {rp(lv.tp1)} ({pct(lv.tp1_pct)}) · {ps['lots']} lot"
    )


def intraday_message(now: datetime, sections: list[tuple], settings: dict) -> str:
    parts = [f"⚡ <b>Sinyal BUY baru · {now:%H:%M} WIB</b>"]
    for preset, items in sections:
        if not items:
            continue
        parts.append(f"<b>━━ {escape(preset.label)} ━━</b>")
        parts.extend(buy_block(r, settings) for r in items)
    return "\n\n".join(parts)


def summary_message(
    title: str,
    now: datetime,
    sections: list[tuple],
    settings: dict,
    breadth: dict | None = None,
    holdings: list[str] | None = None,
    note: str | None = None,
) -> str:
    parts = [f"{title} · {tanggal(now)}"]
    if note:
        parts.append(f"<i>{escape(note)}</i>")
    if breadth:
        parts.append(
            f"📊 Saham naik {breadth['up']} · turun {breadth['down']} · data {breadth['n']} saham\n"
            f"Sinyal BUY: " + ", ".join(f"{k} {v}" for k, v in breadth["buys"].items())
        )
    for preset, items in sections:
        head = f"<b>━━ {escape(preset.label)} ━━</b>"
        if not items:
            parts.append(head + "\nBelum ada yang lolos. WAIT AND SEE.")
            continue
        parts.append(head + "\n" + "\n".join(compact_line(i + 1, r, settings) for i, r in enumerate(items)))
    if holdings:
        parts.append("<b>━━ Portofolio ━━</b>\n" + "\n".join(holdings))
    return "\n\n".join(parts)


# ---------- strategi ----------

def _lot_line(r: dict) -> str:
    s = f"All-in {r['allin']} lot"
    if r.get("risk_lots") is not None and r["risk_lots"] != r["allin"]:
        s += f" · versi aman {r['risk_lots']} lot (risiko {rb(r['risk_rp'])})"
    return s


def gap_message(now: datetime, items: list[dict], cfg: dict) -> str:
    parts = [
        f"🔻 <b>{escape(cfg.get('label', 'Gap Down Rebound'))}</b> · {now:%H:%M} WIB",
        "<i>Data bot telat ±15–30 menit, jadi cek harga di Stockbit. Beli hanya di antara trigger dan batas maks. "
        "Kalau kena, jual sebelum penutupan hari ini (15.45–15.50).</i>",
    ]
    for i, r in enumerate(items, 1):
        sl_pct = (r["sl"] / r["trigger"] - 1) * 100
        zona = rp(r["trigger"]) if r["max_entry"] == r["trigger"] else f"{rp(r['trigger'])}–{rp(r['max_entry'])}"
        if r.get("too_late"):
            status = f"\n    ❌ Sudah di atas batas {rp(r['max_entry'])}. SKIP, kecuali di Stockbit harganya turun lagi ke zona."
        elif r["triggered"]:
            status = "\n    ✅ Sudah lewat trigger, masih di zona beli"
        else:
            status = "\n    ⏳ Belum kena trigger, pasang Auto Order"
        parts.append(
            f"{i}. <b>{r['ticker']}</b> buka {rp(r['open'])} ({pct(r['gap_pct'])} dari {rp(r['prev_close'])}) · "
            f"terakhir {rp(r['price'])}{status}\n"
            f"    Zona beli <b>{zona}</b> · SL {rp(r['sl'])} ({pct(sl_pct)})\n"
            f"    {_lot_line(r)}"
        )
    if cfg.get("note"):
        parts.append(f"<i>{escape(cfg['note'])}</i>")
    return "\n\n".join(parts)


def gap_none_message(now: datetime, cfg: dict) -> str:
    return (
        f"🔻 <b>{escape(cfg.get('label', 'Gap Down Rebound'))}</b> · {now:%H:%M} WIB\n"
        "Data pembukaan hari ini sudah masuk: <b>tidak ada sinyal</b> (tidak ada saham dari daftar pantau "
        "yang dibuka di zona). Hari ini WAIT AND SEE, jangan beli di luar sistem."
    )


def bsjp_message(now: datetime, items: list[dict], gap_open: list[dict], cfg: dict) -> str:
    parts = [f"🌙 <b>{escape(cfg.get('label', 'BSJP'))}</b> · {now:%H:%M} WIB"]
    if gap_open:
        parts.append(
            "⏰ <b>Jual posisi Gap Down hari ini sebelum tutup:</b> "
            + ", ".join(f"{r['ticker']} (sekarang {rp(r['price'])})" for r in gap_open)
        )
    if items:
        parts.append(
            "<i>Beli di harga penutupan (pre-closing 15.50–16.00 atau post-trading 16.01–16.15). "
            "Jual besok di pembukaan (pre-opening 08.45–08.58).</i>"
        )
        parts.append(
            "\n".join(
                f"{i}. <b>{r['ticker']}</b> {rp(r['price'])} ({pct(r['chg_pct'])}) · "
                f"transaksi {big(r['avg_val20'])}/hari · all-in {r['allin']} lot"
                for i, r in enumerate(items, 1)
            )
        )
        if cfg.get("note"):
            parts.append(f"<i>{escape(cfg['note'])}</i>")
    else:
        parts.append("Tidak ada kandidat BSJP hari ini. WAIT AND SEE.")
    return "\n\n".join(parts)


def morning_message(
    now: datetime,
    sells: list[dict],
    based_on: str,
    holdings: list[str],
    gap_cfg: dict | None,
    watch: list[str] | None = None,
    extra: str = "",
) -> str:
    parts = [f"🌅 <b>Pagi</b> · {tanggal(now)}"]
    if sells:
        parts.append(
            "⏰ <b>Kalau kemarin beli BSJP, jual di pembukaan</b> (pre-opening 08.45–08.58): "
            + ", ".join(f"{r['ticker']} ({rp(r['price'])})" for r in sells)
        )
    else:
        parts.append(f"Tidak ada sinyal BSJP dari penutupan {based_on}.")
    if gap_cfg and gap_cfg.get("enabled", True):
        lo, hi = abs(float(gap_cfg.get("gap_max_pct", -4))), abs(float(gap_cfg.get("gap_min_pct", -14)))
        tp, mx = float(gap_cfg.get("trigger_pct", 1)), float(gap_cfg.get("max_entry_pct", 2))
        sl = float(gap_cfg.get("sl_pct", 8))
        g = lambda x: f"{x:g}".replace(".", ",")  # noqa: E731
        parts.append(
            f"🔻 <b>Gap Down jam 09.00</b> · buka <b>Top Losers</b> di Stockbit. Saham dari daftar di bawah yang "
            f"<b>dibuka di zona sinyal</b> (turun {g(lo)}–{g(hi)}%):\n"
            f"• beli di <b>open + tick</b> sesuai daftar (≈ +{g(tp)}%), jangan beli di atas batas maks (≈ +{g(mx)}%)\n"
            f"• SL {g(sl)}% di bawah harga beli, jual sebelum 15.50\n"
            f"• lebih dari satu yang jadi sinyal? Utamakan yang dibuka turun paling dalam\n"
            f"Notif bot ±09.20 kasih angka pastinya (cadangan, datanya telat)."
        )
        if watch:
            prio = float(gap_cfg.get("watch_priority_pct", -5))
            n_detail = int(gap_cfg.get("watch_detail", 15))
            lines = []
            for i, r in enumerate(watch[:n_detail], 1):
                star = "⭐ " if r["chg_pct"] <= prio else ""
                lines.append(
                    f"{i}. {star}<b>{r['ticker']}</b> {rp(r['close'])} ({pct(r['chg_pct'])})\n"
                    f"    Sinyal kalau buka {rp(r['zone_lo'])}–{rp(r['zone_hi'])} → beli open +{r['ticks_trigger']} tick "
                    f"(maks +{r['ticks_max']} tick)"
                )
            rest = watch[n_detail:]
            if rest:
                lines.append("Lainnya (peluang kecil): " + " · ".join(r["ticker"] for r in rest))
            parts.append(
                f"<b>Daftar pantau, urut peluang tertinggi</b> ({len(watch)} saham)\n"
                f"<i>⭐ = kemarin turun ≥{g(abs(prio))}%: dari data 2022–2026 sekitar 1 dari 9 jadi sinyal besoknya. "
                f"Tanpa ⭐ sekitar 1 dari 50.</i>\n" + "\n".join(lines)
            )
        else:
            parts.append("Daftar pantau kosong: kemarin tidak ada saham likuid yang turun cukup dalam.")
    if extra:
        parts.append(extra)
    if holdings:
        parts.append("<b>━━ Portofolio ━━</b>\n" + "\n".join(holdings))
    return "\n\n".join(parts)


def close_message(
    now: datetime, gap_today: list[dict], gap_results: list, bsjp_y: list[dict], holdings: list[str], extra: str = ""
) -> str:
    parts = [f"🌇 <b>Rekap hari ini</b> · {tanggal(now)}"]
    if gap_today:
        lines, got = [], []
        for r, res in zip(gap_today, gap_results):
            if res is None:
                lines.append(f"• {r['ticker']}: tidak kena trigger {rp(r['trigger'])} (high {rp(r['high'])})")
            else:
                got.append(res)
                how = "kena SL" if r["low"] <= r["sl"] else f"tutup {rp(r['price'])}"
                lines.append(f"• {r['ticker']}: beli {rp(r['trigger'])} → {how}: <b>{pct(res)}</b>")
        avg = f" · rata2 <b>{pct(sum(got) / len(got))}</b>" if got else ""
        parts.append(
            f"<b>Gap Down Rebound</b>: {len(gap_today)} sinyal, {len(got)} kena trigger{avg}\n" + "\n".join(lines)
        )
    else:
        parts.append("<b>Gap Down Rebound</b>: tidak ada sinyal hari ini.")
    if bsjp_y:
        avg = sum(r["result"] for r in bsjp_y) / len(bsjp_y)
        parts.append(
            f"<b>BSJP kemarin → jual open hari ini</b>: rata2 <b>{pct(avg)}</b>\n"
            + "\n".join(f"• {r['ticker']}: {rp(r['price'])} → {rp(r['open_next'])}: {pct(r['result'])}" for r in bsjp_y)
        )
    if extra:
        parts.append(extra)
    if holdings:
        parts.append("<b>━━ Portofolio ━━</b>\n" + "\n".join(holdings))
    parts.append("<i>Angka sudah termasuk fee beli 0,15% + jual 0,25%.</i>")
    return "\n\n".join(parts)
