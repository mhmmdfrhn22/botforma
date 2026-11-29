"""Membaca file konfigurasi di folder config/."""

from __future__ import annotations

import os
from pathlib import Path

import yaml

from .scoring import Preset

ROOT = Path(__file__).resolve().parent.parent
CONFIG_DIR = ROOT / "config"


def _load(name: str) -> dict:
    p = CONFIG_DIR / name
    if not p.exists():
        return {}
    with open(p, encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def settings() -> dict:
    return _load("settings.yaml")


def presets(enabled: list[str] | None = None) -> list[Preset]:
    raw = _load("presets.yaml")
    keys = enabled or list(raw)
    out = []
    for k in keys:
        if k not in raw:
            raise ValueError(f"Preset '{k}' tidak ada di config/presets.yaml. Pilihan: {list(raw)}")
        out.append(Preset.from_dict(k, raw[k]))
    return out


def strategies() -> dict:
    return _load("strategies.yaml")


def portfolio() -> list[dict]:
    """Posisi yang dipantau. Kalau secret PORTFOLIO_YAML diisi, isinya dipakai
    (supaya repo bisa publik tanpa memperlihatkan isi portofolio)."""
    env = os.environ.get("PORTFOLIO_YAML", "").strip()
    if env:
        return (yaml.safe_load(env) or {}).get("positions") or []
    return _load("portfolio.yaml").get("positions") or []


def tickers(path: str | None = None) -> list[str]:
    p = Path(path) if path else CONFIG_DIR / "tickers.txt"
    if not p.is_absolute():
        p = ROOT / p
    out = []
    for line in p.read_text(encoding="utf-8").splitlines():
        t = line.strip().upper()
        if t and not t.startswith("#"):
            out.append(t.replace(".JK", ""))
    return sorted(set(out))
