import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "research"))
import fast  # noqa: E402
import lab  # noqa: E402
from fast import FLIP, NONE, SAME, Rules  # noqa: E402
from nifty_sma import checks, config, data  # noqa: E402
from nifty_sma.data import OptionBook, Session  # noqa: E402
from nifty_sma.engine import Engine, to_frame  # noqa: E402
from older_data import black_scholes  # noqa: E402


def market(seed=0, days=40):
    """Random index minutes, with options priced from them."""
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range("2025-01-06", periods=days)
    ts = np.concatenate([pd.date_range(d + pd.Timedelta(minutes=555), periods=375, freq="min") for d in dates])
    p = (20000 + rng.normal(0, 6, len(ts)).cumsum()).round(2)
    q = (p + rng.normal(0, 3, len(ts))).round(2)
    m = pd.DataFrame({"ts": ts, "open": p, "high": np.maximum(p, q) + 2, "low": np.minimum(p, q) - 2, "close": q})
    sessions = data.build_sessions(m, 30, 22, 60)
    left = np.linspace(0.012, 0.004, 375)
    for s in sessions:
        strikes = np.arange(np.floor(min(s.low) / 50) * 50 - 100, max(s.high) + 151, 50)
        o, h, lo, c = (np.array(x) for x in (s.open, s.high, s.low, s.close))
        call = np.stack([black_scholes(x, strikes[:, None], left, True) for x in (o, h, lo, c)], -1)
        put = np.stack([black_scholes(x, strikes[:, None], left, False) for x in (o, lo, h, c)], -1)
        s.options = OptionBook(strikes, np.maximum(np.stack([call, put]), 0.05).round(2))
    return m, sessions


CASES = {
    "refined": ({}, 0.0, 0, Rules()),
    "original stops": ({"risk": {"trade_loss": {"pct": 0.02}, "trailing": {"activation": 100, "lock": 90, "distance": 10}}}, 0.0, 0,
                       Rules(activation=100, lock=90, distance=10, stop=0.02 * 3_200_000 / 1300)),
    "final rules": ({"risk": {"trailing": fast.FINAL_TRAIL}}, 0.05, 3, Rules(**fast.FINAL_TRAIL)),
    "tight daily limit, no trade after a stop": ({"strategy": {"after_trade_stop": "none"}, "risk": {"daily_loss": {"pct": 0.012}}}, 0.02, 2,
                                                 Rules(after_stop=NONE, daily_loss=38_400)),
}


@pytest.mark.parametrize("name", CASES)
def test_fast_copy_matches_the_engine(name):
    change, band, need, rules = CASES[name]
    minutes, sessions = market()
    base = config.override(config.load(), {"risk": {
        "trade_loss": {"pct": 0.01, "cadence": "tick"}, "daily_loss": {"cadence": "tick"},
        "trailing": {"activation": 40, "lock": 28, "distance": 12, "update_cadence": "tick", "trigger_cadence": "tick"}}})
    books = {s.date: s.options for s in sessions}
    sessions = data.build_sessions(minutes, 30, 22, 60, band)
    for s in sessions:
        s.options = books[s.date]
    mk = fast.pack(sessions, minutes)
    allow = None
    if need:
        checks.apply(sessions, minutes, need)
        allow = lab.passes(lab.features(mk, 30, 22)) >= need
    a = to_frame(Engine(config.override(base, change)).run(sessions))
    b = fast.trades(mk, fast.sma_signal(mk, 30, 22, band), rules, allow)
    assert len(a) == len(b) > 30
    assert a.entry_minute.tolist() == b.entry_minute.tolist() and a.exit_minute.tolist() == b.exit_minute.tolist()
    assert a.exit_reason.tolist() == b.reason.tolist()
    np.testing.assert_allclose(a.net, b.net, atol=0.01)


def test_checks_use_only_earlier_prices():
    minutes, sessions = market()
    checks.apply(sessions, minutes)
    before = [s.refused for s in sessions]
    last = minutes.ts.dt.normalize() == sessions[-1].date
    minutes.loc[last & (minutes.ts.dt.hour * 60 + minutes.ts.dt.minute >= 720), ["open", "high", "low", "close"]] += 300
    for i in range(720 - 555, 375):  # from 12:00 on the last day
        for x in (sessions[-1].open, sessions[-1].high, sessions[-1].low, sessions[-1].close):
            x[i] += 300
    checks.apply(sessions, minutes)
    after = [s.refused for s in sessions]
    assert before[:-1] == after[:-1]
    assert {x for x in before[-1] if x[0] <= 165} == {x for x in after[-1] if x[0] <= 165}


def test_band_changes_side_only_when_price_is_clear_of_the_sma():
    ts = np.concatenate([pd.date_range(d + pd.Timedelta(minutes=555), periods=375, freq="min") for d in pd.bdate_range("2025-01-06", periods=5)])
    p = np.full(len(ts), 20000.0)
    p[-300:-150] = 20005  # 0.025% above: inside the band
    p[-150:] = 20060  # clearly above
    m = pd.DataFrame({"ts": ts, "open": p, "high": p, "low": p, "close": p})
    m.loc[0:29, "close"] = 20100.0  # so the second candle starts below its SMA
    plain, banded = (data.build_sessions(m, 30, 2, 60, b)[-1].signal for b in (0.0, 0.05))
    assert plain[90] == 1 and banded[90] == -1
    assert plain[240] == banded[240] == 1


# ---- rules only the fast copy has: one day, one strike, prices set by hand ----

def one_day(put, high=None, low=None, side=1):
    put = np.array(put, float)
    index = np.full(375, 20000.0)
    bars = np.stack([put, put if high is None else high, put if low is None else low, put], -1)
    s = Session(pd.Timestamp("2025-01-06"), *(index.tolist() for _ in range(4)), {}, side)
    s.options = OptionBook(np.array([20000.0]), np.stack([bars[None], bars[None]]))
    mk = fast.pack([s], pd.DataFrame())
    signal = np.zeros((1, 376), np.int8)
    signal[0, 30::30] = side
    return mk, (signal, np.array([side], np.int8))


def path(**at):
    """100 until minute m, then the given price from it: path(m70=90)."""
    p = np.full(375, 100.0)
    for k, v in at.items():
        p[int(k[1:]):] = v
    return p


FREE = dict(slip=0.0, brokerage=0.0, stop=20.0, activation=0.0)


def test_target_fills_at_its_price_without_slippage():
    t = fast.trades(*one_day(path(m70=85, m80=70)), Rules(**FREE | dict(slip=0.5, target=20)))
    assert t.reason.tolist() == ["target"]
    assert t.entry_price[0] == 99.5 and t.exit_price[0] == pytest.approx(70.5)  # price jumped through the target
    p = path(m70=95)
    low = p.copy()
    low[90] = 75
    t = fast.trades(*one_day(p, low=low), Rules(**FREE | dict(slip=0.5, target=20)))
    assert t.exit_minute[0] == 91 and t.exit_price[0] == pytest.approx(79.5)


def test_time_stop_leaves_a_trade_that_goes_nowhere():
    t = fast.trades(*one_day(path(m70=101)), Rules(**FREE | dict(time_stop=60, time_points=0)))
    assert (t.reason[0], t.exit_minute[0]) == ("time_stop", 120)


def test_same_side_again_after_a_stop():
    falls_back = path(m70=125, m80=100)
    assert len(fast.trades(*one_day(falls_back), Rules(**FREE | dict(after_stop=FLIP)))) == 1
    t = fast.trades(*one_day(falls_back), Rules(**FREE | dict(after_stop=SAME)))
    assert t.entry_minute.tolist() == [60, 90] and t.reason.tolist() == ["trade_loss", "day_end"]
    t = fast.trades(*one_day(falls_back), Rules(**FREE | dict(after_stop=SAME, cooldown=30)))
    assert t.entry_minute.tolist() == [60, 120]


def test_limit_order_waits_then_uses_the_market():
    p = path(m70=99)
    rules = Rules(**FREE | dict(slip=0.5, limit=2, limit_minutes=5))
    t = fast.trades(*one_day(p), rules)
    assert (t.entry_minute[0], t.entry_price[0]) == (65, 99.5)  # not filled: a market order after 5 minutes
    assert len(fast.trades(*one_day(p), fast.replace(rules, limit_then_market=0))) == 0
    high = p.copy()
    high[62] = 102.5  # trades through the limit
    t = fast.trades(*one_day(p, high=high), rules)
    assert (t.entry_minute[0], t.entry_price[0]) == (62, 102.0)


def test_helper_exit_and_entry_checks():
    mk, signal = one_day(path(m70=99))
    leave = np.zeros((1, 376), np.int8)
    leave[0, 100] = -1
    t = fast.trades(mk, signal, Rules(**FREE), leave=leave)
    assert (t.reason[0], t.exit_minute[0]) == ("helper_exit", 100)
    allow = np.zeros((1, 376, 2), bool)
    assert len(fast.trades(mk, signal, Rules(**FREE), allow)) == 0
