"""Fraksi harga BEI dan pembulatan harga ke tick yang valid."""

from __future__ import annotations

import math

# (batas atas harga, fraksi). Ubah di sini kalau BEI mengganti aturan fraksi.
TICK_TABLE = [(200, 1), (500, 2), (2000, 5), (5000, 10), (float("inf"), 25)]


def tick_size(price: float) -> int:
    for limit, tick in TICK_TABLE:
        if price < limit:
            return tick
    return 25


def round_down(price: float) -> int:
    t = tick_size(price)
    return int(math.floor(price / t) * t)


def round_up(price: float) -> int:
    t = tick_size(price)
    return int(math.ceil(price / t) * t)


def round_near(price: float) -> int:
    t = tick_size(price)
    return int(round(price / t) * t)
