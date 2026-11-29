"""Format angka gaya Indonesia (titik ribuan, koma desimal)."""

from __future__ import annotations

import math


def _bad(x) -> bool:
    try:
        return x is None or math.isnan(float(x))
    except (TypeError, ValueError):
        return True


def rp(x, dec: int = 0) -> str:
    """5675 -> '5.675'"""
    if _bad(x):
        return "-"
    s = f"{float(x):,.{dec}f}"
    return s.replace(",", "_").replace(".", ",").replace("_", ".")


def pct(x, dec: int = 1, sign: bool = True) -> str:
    """2.345 -> '+2,3%'"""
    if _bad(x):
        return "-"
    s = f"{float(x):+.{dec}f}" if sign else f"{float(x):.{dec}f}"
    return s.replace(".", ",").replace("-", "−") + "%"


def big(x) -> str:
    """1_370_000_000_000 -> 'Rp1,37 T'; 47_000_000_000 -> 'Rp47 M'"""
    if _bad(x):
        return "-"
    x = float(x)
    if x >= 1e12:
        return "Rp" + f"{x / 1e12:.2f}".replace(".", ",") + " T"
    if x >= 1e9:
        return "Rp" + f"{x / 1e9:.0f}" + " M"
    if x >= 1e6:
        return "Rp" + f"{x / 1e6:.0f}" + " jt"
    return "Rp" + rp(x)


def rb(x) -> str:
    """50000 -> 'Rp50rb'"""
    if _bad(x):
        return "-"
    x = float(x)
    if x >= 1e6:
        return "Rp" + f"{x / 1e6:.2f}".replace(".", ",") + "jt"
    return "Rp" + f"{x / 1e3:.0f}" + "rb"
