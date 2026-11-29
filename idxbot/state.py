"""Menyimpan sinyal yang sudah dikirim hari ini, supaya Telegram tidak dibanjiri alert yang sama."""

from __future__ import annotations

import json
from datetime import datetime

from .config import ROOT

STATE_FILE = ROOT / "state" / "state.json"


class State:
    def __init__(self, today: str):
        self.today = today
        self.data = {"date": today, "alerted": {}, "positions": {}}
        if STATE_FILE.exists():
            try:
                old = json.loads(STATE_FILE.read_text(encoding="utf-8"))
                if old.get("date") == today:
                    self.data = old
            except (json.JSONDecodeError, OSError):
                pass

    def already(self, bucket: str, key: str, now: datetime, realert_minutes: int = 0) -> bool:
        ts = self.data.setdefault(bucket, {}).get(key)
        if not ts:
            return False
        if realert_minutes <= 0:
            return True
        prev = datetime.fromisoformat(ts)
        return (now - prev).total_seconds() < realert_minutes * 60

    def mark(self, bucket: str, key: str, now: datetime) -> None:
        self.data.setdefault(bucket, {})[key] = now.isoformat()

    def save(self) -> None:
        STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
        STATE_FILE.write_text(json.dumps(self.data, indent=1, default=str), encoding="utf-8")
