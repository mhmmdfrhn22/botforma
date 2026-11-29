"""Bantuan setup Telegram.

  python -m idxbot.telegram_setup            -> tampilkan chat id dari pesan terbaru ke bot
  python -m idxbot.telegram_setup --test     -> kirim pesan uji ke TELEGRAM_CHAT_ID
"""

from __future__ import annotations

import argparse
import os
import sys

import requests

from . import telegram


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", action="store_true", help="kirim pesan uji")
    args = ap.parse_args()

    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    if not token:
        print("Set dulu environment TELEGRAM_BOT_TOKEN (token dari @BotFather).")
        return 1

    if args.test:
        ok = telegram.send("✅ <b>IDX Signal Bot</b> tersambung. Sinyal akan dikirim ke chat ini.")
        print("Terkirim." if ok else "Gagal. Cek token dan TELEGRAM_CHAT_ID.")
        return 0 if ok else 1

    r = requests.get(f"https://api.telegram.org/bot{token}/getUpdates", timeout=20)
    data = r.json()
    if not data.get("ok"):
        print("Token salah atau bot belum aktif:", data)
        return 1
    seen = {}
    for u in data.get("result", []):
        msg = u.get("message") or u.get("channel_post") or {}
        chat = msg.get("chat") or {}
        if chat:
            seen[chat["id"]] = chat.get("title") or chat.get("first_name") or chat.get("username")
    if not seen:
        print("Belum ada pesan. Buka bot kamu di Telegram, kirim /start, lalu jalankan lagi.")
        return 1
    print("Chat ID yang ditemukan:")
    for cid, name in seen.items():
        print(f"  {cid}  ({name})")
    print("\nSimpan angka itu sebagai secret TELEGRAM_CHAT_ID di GitHub.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
