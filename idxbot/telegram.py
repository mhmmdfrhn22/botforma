"""Kirim pesan ke Telegram lewat Bot API."""

from __future__ import annotations

import logging
import os

import requests

log = logging.getLogger(__name__)
LIMIT = 3900  # batas Telegram 4096 karakter, sisakan ruang


def _chunks(text: str) -> list[str]:
    parts, cur = [], ""
    for block in text.split("\n\n"):
        piece = (cur + "\n\n" + block) if cur else block
        if len(piece) <= LIMIT:
            cur = piece
            continue
        if cur:
            parts.append(cur)
        while len(block) > LIMIT:
            parts.append(block[:LIMIT])
            block = block[LIMIT:]
        cur = block
    if cur:
        parts.append(cur)
    return parts


def send(text: str, dry_run: bool = False) -> bool:
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    chats = [c.strip() for c in os.getenv("TELEGRAM_CHAT_ID", "").split(",") if c.strip()]
    if dry_run or not token or not chats:
        if not dry_run:
            log.warning("TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID belum diisi, pesan hanya dicetak.")
        print("\n" + "=" * 60 + "\n" + text + "\n" + "=" * 60)
        return False
    ok = True
    for chat in chats:
        for part in _chunks(text):
            try:
                r = requests.post(
                    f"https://api.telegram.org/bot{token}/sendMessage",
                    data={
                        "chat_id": chat,
                        "text": part,
                        "parse_mode": "HTML",
                        "disable_web_page_preview": "true",
                    },
                    timeout=20,
                )
                if r.status_code != 200:
                    ok = False
                    log.error("Telegram error %s: %s", r.status_code, r.text[:300])
            except requests.RequestException as e:
                ok = False
                log.error("Gagal kirim Telegram: %s", e)
    return ok
