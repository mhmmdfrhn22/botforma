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
