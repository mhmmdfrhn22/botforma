"""Jam perdagangan BEI dalam WIB."""

from __future__ import annotations

from datetime import datetime, time
from zoneinfo import ZoneInfo

WIB = ZoneInfo("Asia/Jakarta")

DEFAULT = {
    "mon_thu": [["09:00", "12:00"], ["13:30", "15:50"]],
    "fri": [["09:00", "11:30"], ["14:00", "15:50"]],
}


def now_wib() -> datetime:
    return datetime.now(WIB)


def _t(s: str) -> time:
    h, m = s.split(":")
    return time(int(h), int(m))


def sessions_for(dt: datetime, cfg: dict | None = None) -> list[tuple[time, time]]:
    cfg = cfg or DEFAULT
    if dt.weekday() >= 5:
        return []
    key = "fri" if dt.weekday() == 4 else "mon_thu"
    return [(_t(a), _t(b)) for a, b in cfg.get(key, DEFAULT[key])]


def is_open(dt: datetime, cfg: dict | None = None) -> bool:
    t = dt.timetz().replace(tzinfo=None)
    return any(a <= t <= b for a, b in sessions_for(dt, cfg))


def fraction_elapsed(dt: datetime, cfg: dict | None = None) -> float:
    """Porsi menit perdagangan hari ini yang sudah lewat (0..1)."""
    sess = sessions_for(dt, cfg)
    if not sess:
        return 1.0
    mins = lambda t: t.hour * 60 + t.minute  # noqa: E731
    now = dt.hour * 60 + dt.minute
    total = sum(mins(b) - mins(a) for a, b in sess)
    done = sum(max(0, min(now, mins(b)) - mins(a)) for a, b in sess)
    return max(0.0, min(1.0, done / total)) if total else 1.0
