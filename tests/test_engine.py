"""Tes tanpa internet: indikator, skor, level, sesi, dan alur run (dry run)."""

from __future__ import annotations

from datetime import datetime

import numpy as np
import pytest

from idxbot import backtest, config, engine, indicators, run, session, strategies, ticks
from idxbot.scoring import compute_levels, evaluate, position_size
from tests import synth


def test_tick_rounding():
    assert ticks.tick_size(150) == 1
    assert ticks.tick_size(250) == 2
    assert ticks.tick_size(1500) == 5
    assert ticks.tick_size(3000) == 10
    assert ticks.tick_size(9950) == 25
    assert ticks.round_down(1503) == 1500
    assert ticks.round_up(1501) == 1505
    assert ticks.round_down(9960) == 9950


def test_indicators_ranges():
    df = indicators.compute(synth.random_walk(seed=3))
    r = df["rsi"].dropna()
    assert ((r >= 0) & (r <= 100)).all()
    k = df["stoch_k"].dropna()
    assert ((k >= 0) & (k <= 100)).all()
    assert (df["atr"].dropna() > 0).all()


@pytest.mark.parametrize("price", [87, 129, 356, 1510, 3990, 9950])
def test_levels_on_tick_grid(price):
    atr = price * 0.05
    for p in config.presets():
        lv = compute_levels(price, atr, p.exits)
        assert lv.sl < lv.entry < lv.tp1 <= lv.tp2
        assert lv.sl % ticks.tick_size(lv.sl) == 0
        assert lv.tp1 % ticks.tick_size(lv.tp1) == 0
        sl_pct = -lv.sl_pct
        assert p.exits.get("sl_min_pct", 0) - 1 <= sl_pct <= p.exits.get("sl_max_pct", 99) + 1


def test_position_size_respects_risk_and_capital():
    lv = compute_levels(9950, 9950 * 0.05, {"sl_atr": 0.5, "sl_min_pct": 2, "sl_max_pct": 4, "tp_r": [2, 3]})
    ps = position_size(lv, 2_500_000, 50_000)
    assert ps["risk"] <= 50_000
    assert ps["cost"] <= 2_500_000


def test_breakout_gets_buy_signal():
    df = indicators.compute(synth.breakout())
    p = config.presets(["momentum5"])[0]
    ev = evaluate(df, p)
    assert ev["signal"].iloc[-1] == "BUY"
    assert ev["breakout_20d"].iloc[-1] > 0


def test_session_fraction():
    mon_0900 = datetime(2026, 11, 30, 9, 0, tzinfo=session.WIB)
    mon_1200 = datetime(2026, 11, 30, 12, 45, tzinfo=session.WIB)
    sun = datetime(2026, 11, 29, 10, 0, tzinfo=session.WIB)
    assert session.is_open(datetime(2026, 11, 30, 10, 0, tzinfo=session.WIB))
    assert not session.is_open(mon_1200)  # istirahat siang
    assert not session.is_open(sun)
    assert session.fraction_elapsed(mon_0900) == 0
    assert 0.5 < session.fraction_elapsed(mon_1200) < 0.6


def test_run_dry_end_to_end(monkeypatch, capsys):
    u = synth.universe()
    monkeypatch.setattr("idxbot.data.download", lambda tickers, **kw: {t: u[t] for t in tickers if t in u})
    monkeypatch.setattr("idxbot.config.tickers", lambda path=None: list(u))
    monkeypatch.setattr("idxbot.config.portfolio", lambda: [{"ticker": "TPIA", "avg_price": 1950, "lots": 23}])
    monkeypatch.setattr("idxbot.state.STATE_FILE", __import__("pathlib").Path("/tmp/idxbot_test_state.json"))
    assert run.main(["--mode", "bsjp", "--force", "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert "BSJP" in out and "BOOM" in out  # BOOM +8%, tutup di bawah high
    assert run.main(["--mode", "premarket", "--force", "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert "Pagi" in out and "TPIA" in out
    assert run.main(["--mode", "close", "--force", "--dry-run"]) == 0
    assert "Rekap hari ini" in capsys.readouterr().out


def test_backtest_finds_no_edge_on_random_data():
    """Di data acak, skor tidak boleh terlihat 'ajaib'. Kalau iya, backtest-nya bocor."""
    u = {f"S{i}": synth.random_walk(n=500, seed=i, vol=0.03, base_volume=30_000_000) for i in range(30)}
    prep = engine.prepare(u)
    p = config.presets(["momentum5"])[0]
    fees = {"buy": 0.0015, "sell": 0.0025}
    allt = []
    for t, df in prep.items():
        ev = evaluate(df, p)
        tr = backtest.simulate(df, ev["pass"], p.exits, "daytrade", 1, fees)
        if not tr.empty:
            allt.append(tr["net"].to_numpy())
    net = np.concatenate(allt)
    assert net.mean() < 0.002


FEES = {"buy": 0.0015, "sell": 0.0025}
GAP_CFG = config.strategies()["gap_rebound"]
BSJP_CFG = config.strategies()["bsjp"]


def test_gap_signal_detected_and_levels():
    prep = engine.prepare({"GAPX": synth.gap_down()})
    sig = strategies.gap_signals(prep, GAP_CFG, 2_500_000, 50_000, FEES["buy"])
    assert [r["ticker"] for r in sig] == ["GAPX"]
    r = sig[0]
    assert r["trigger"] > r["open"] and r["sl"] < r["trigger"]
    assert r["trigger"] % ticks.tick_size(r["trigger"]) == 0
    assert r["triggered"] and r["allin"] >= r["risk_lots"] > 0
    assert strategies.gap_result(r, FEES) > 0


def test_gap_signal_skips_after_green_day_and_shallow_gap():
    green = engine.prepare({"G": synth.gap_down(prev_chg=0.03)})
    shallow = engine.prepare({"S": synth.gap_down(gap=-0.02)})
    assert strategies.gap_signals(green, GAP_CFG, 2_500_000, 50_000, 0.0015) == []
    assert strategies.gap_signals(shallow, GAP_CFG, 2_500_000, 50_000, 0.0015) == []


def test_bsjp_excludes_close_at_high():
    df = synth.breakout()
    prep = engine.prepare({"B": df})
    assert [r["ticker"] for r in strategies.bsjp_signals(prep, BSJP_CFG, 2_500_000, 0.0015)] == ["B"]
    df2 = df.copy()
    df2.loc[df2.index[-1], "High"] = df2["Close"].iloc[-1]  # tutup di high = mungkin ARA terkunci
    prep2 = engine.prepare({"B": df2})
    assert strategies.bsjp_signals(prep2, BSJP_CFG, 2_500_000, 0.0015) == []


def test_strategy_backtests_match_live_rules():
    df = synth.gap_down()
    prep = engine.prepare({"GAPX": df})["GAPX"]
    tr = strategies.gap_trades(prep, GAP_CFG, FEES)
    live = strategies.gap_signals({"GAPX": prep}, GAP_CFG, 2_500_000, 50_000, FEES["buy"])[0]
    last = tr[tr["date"] == prep.index[-1]].iloc[0]
    assert last["entry"] == live["trigger"]
    assert abs(last["net"] * 100 - strategies.gap_result(live, FEES)) < 1e-9
    b = strategies.bsjp_trades(engine.prepare({"B": synth.breakout()})["B"], BSJP_CFG, FEES)
    assert b["net"].notna().all()


def test_gap_max_entry_guard_and_watchlist():
    df = synth.gap_down()
    prep = engine.prepare({"GAPX": df})
    r = strategies.gap_signals(prep, GAP_CFG, 2_500_000, 50_000, FEES["buy"])[0]
    assert r["trigger"] <= r["max_entry"] < r["open"] * 1.03
    assert r["too_late"]  # synth close = open +4%, di atas batas open +2%
    # daftar pantau pagi: dihitung dari baris kemarin (yang merah)
    w = strategies.gap_watchlist(prep, GAP_CFG, i=-2)
    assert [x["ticker"] for x in w] == ["GAPX"]
    x = w[0]
    assert x["zone_lo"] < x["zone_hi"] < x["close"]
    assert x["zone_hi"] <= x["close"] * 0.96 and x["zone_lo"] > x["close"] * 0.86
    assert 1 <= x["ticks_trigger"] <= x["ticks_max"]
    mild = engine.prepare({"M": synth.gap_down(prev_chg=-0.01)})
    assert strategies.gap_watchlist(mild, GAP_CFG, i=-2) == []


def test_stale_messages_skipped_and_sent_once(monkeypatch, capsys, tmp_path):
    u = synth.universe()
    monkeypatch.setattr("idxbot.data.download", lambda tickers, **kw: {t: u[t] for t in tickers if t in u})
    monkeypatch.setattr("idxbot.config.tickers", lambda path=None: list(u))
    monkeypatch.setattr("idxbot.config.portfolio", lambda: [])
    monkeypatch.setattr("idxbot.state.STATE_FILE", tmp_path / "state.json")
    sent = []
    monkeypatch.setattr("idxbot.telegram.send", lambda text, dry_run=False: sent.append(text))
    last = u["BOOM"].index[-1]
    # BSJP yang baru jalan jam 21.00 (jadwal GitHub telat) tidak boleh terkirim
    late = datetime(last.year, last.month, last.day, 21, 0, tzinfo=session.WIB)
    monkeypatch.setattr("idxbot.session.now_wib", lambda: late)
    assert run.main(["--mode", "bsjp"]) == 0
    assert sent == []
    # di jendela waktunya terkirim, tapi hanya sekali walau dipicu dua kali
    ok = datetime(last.year, last.month, last.day, 15, 30, tzinfo=session.WIB)
    monkeypatch.setattr("idxbot.session.now_wib", lambda: ok)
    assert run.main(["--mode", "bsjp"]) == 0
    assert run.main(["--mode", "bsjp"]) == 0
    assert len(sent) == 1 and "BSJP" in sent[0]


def test_intraday_sends_no_signal_notice_once(monkeypatch, tmp_path):
    u = {"FLAT": synth.random_walk(seed=11, base_volume=40_000_000)}
    monkeypatch.setattr("idxbot.data.download", lambda tickers, **kw: {t: u[t] for t in tickers if t in u})
    monkeypatch.setattr("idxbot.config.tickers", lambda path=None: list(u))
    monkeypatch.setattr("idxbot.config.portfolio", lambda: [])
    monkeypatch.setattr("idxbot.state.STATE_FILE", tmp_path / "state.json")
    sent = []
    monkeypatch.setattr("idxbot.telegram.send", lambda text, dry_run=False: sent.append(text))
    last = u["FLAT"].index[-1]
    t = datetime(last.year, last.month, last.day, 9, 25, tzinfo=session.WIB)
    monkeypatch.setattr("idxbot.session.now_wib", lambda: t)
    monkeypatch.setattr("idxbot.session.is_open", lambda now, cfg=None: True)
    assert run.main(["--mode", "intraday"]) == 0
    assert run.main(["--mode", "intraday"]) == 0
    assert len(sent) == 1 and "tidak ada sinyal" in sent[0]
