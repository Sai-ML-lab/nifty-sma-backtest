import numpy as np
import pandas as pd
import pytest

from nifty_sma import config, data
from nifty_sma.costs import FUTURES, CostModel
from nifty_sma.data import OptionBook, Session
from nifty_sma.engine import Engine, to_frame
from nifty_sma.whipsaw import trailing

DAY = pd.Timestamp("2025-01-06")


def cfg(**changes):
    """100 units and 100,000 capital: trade limit 20 points, daily limit 50 points. No costs."""
    base = config.override(config.load(), {
        "position": {"instrument": "futures", "quantity": 100, "capital": 100000},
        "execution": {"slippage_points": 0.0}, "costs": {"enabled": False}})
    return config.override(base, changes)


def cadence(c):
    return {"trade_loss": {"cadence": c}, "daily_loss": {"cadence": c},
            "trailing": {"update_cadence": c, "trigger_cadence": c}}


def session(moves, signals, start=1000.0, prior=1):
    """Price stays at `start` and jumps to moves[minute] from that minute on; signals default to +1."""
    price, out = start, []
    for i in range(375):
        price = moves.get(i, price)
        out.append(price)
    sig = {m: 1 for m in range(30, 361, 30)}
    sig.update(signals)
    return Session(DAY, out[:], out[:], out[:], out[:], sig, prior)


def run(s, **changes):
    return Engine(cfg(**changes)).run([s])


def test_initial_entry_follows_signal_at_1015():
    for side in (1, -1):
        t = run(session({}, {m: side for m in range(30, 361, 30)}))
        assert [(x.side, x.entry_minute, x.entry_reason) for x in t] == [(side, 60, "initial")]
        assert (t[0].exit_minute, t[0].exit_reason) == (360, "day_end")


def test_tie_at_entry_uses_last_known_side():
    assert run(session({}, {60: 0}, prior=-1))[0].side == -1


def test_flip_exits_and_reverses_at_same_price():
    t = run(session({85: 1005}, {m: -1 for m in range(120, 361, 30)}))
    assert [(x.side, x.exit_reason) for x in t] == [(1, "sma_flip"), (-1, "day_end")]
    assert t[0].exit_minute == t[1].entry_minute == 120
    assert t[0].exit_price == t[1].entry_price == 1005


def test_no_new_entry_at_square_off():
    t = run(session({}, {360: -1}))
    assert len(t) == 1 and t[0].exit_reason == "day_end"


def test_trade_loss_waits_for_its_cadence_and_does_not_reverse():
    s = session({62: 975}, {})
    for c, minute in ((15, 75), (5, 65), (1, 63)):
        t = run(s, risk=cadence(c))
        assert [(x.exit_reason, x.exit_minute) for x in t] == [("trade_loss", minute)]


def test_cadences_are_independent():
    t = run(session({62: 975}, {}), risk={"trade_loss": {"cadence": 5}})
    assert t[0].exit_minute == 65


def test_risk_beats_flip_on_the_same_minute_and_blocks_reversal():
    t = run(session({85: 975}, {m: -1 for m in range(90, 361, 30)}))
    assert [x.exit_reason for x in t] == ["trade_loss"]


def test_reentry_policy_after_stop():
    s = session({62: 975}, {m: -1 for m in range(180, 361, 30)})
    assert [(x.side, x.entry_minute) for x in run(s)] == [(1, 60), (-1, 180)]
    assert len(run(s, strategy={"after_trade_stop": "none"})) == 1


def test_daily_loss_counts_all_trades_and_locks_the_day():
    # Three losing legs: -18, -18, then -15 breaches 50 points in total.
    sig = {m: 1 for m in range(30, 361, 30)}
    sig.update({120: -1, 150: -1, 180: 1, 210: 1, 240: -1, 270: -1, 300: 1, 330: 1})
    t = run(session({85: 982, 170: 1000, 185: 985}, sig))
    assert [x.exit_reason for x in t] == ["sma_flip", "sma_flip", "daily_loss"]
    assert sum(x.points for x in t) == -51


def test_daily_loss_includes_charges():
    s = session({62: 951}, {})
    risk = {"trade_loss": {"enabled": False}}
    assert run(s, risk=risk)[0].exit_reason == "day_end"
    assert run(s, risk=risk, costs={"enabled": True, "brokerage_per_order": 60})[0].exit_reason == "daily_loss"


def test_trailing_table_from_requirements():
    e = Engine(cfg())
    levels = []
    for p in (99, 100, 110, 120, 150, 145):
        e.trail.update(p)
        levels.append(e.trail.level)
    assert levels == [None, 90, 100, 110, 140, 140]


@pytest.mark.parametrize("a,lock,d", [(40, 28, 12), (45, 33, 12)])
def test_earlier_trailing_configs(a, lock, d):
    e = Engine(cfg(risk={"trailing": {"activation": a, "lock": lock, "distance": d}}))
    e.trail.update(a - 1)
    assert e.trail.level is None
    e.trail.update(a)
    assert e.trail.level == lock


def test_trailing_exit_long_and_short_on_schedule():
    for side in (1, -1):
        sig = {m: side for m in range(30, 361, 30)}
        s = session({70: 1000 + side * 120, 80: 1000 + side * 105}, sig)
        t = run(s)
        assert (t[0].exit_reason, t[0].exit_minute, t[0].points, t[0].exit_level) == ("trailing_stop", 90, 105, 110)


def one_bar(o, h, l, c, minute=61):
    s = session({minute: c}, {})
    s.open[minute], s.high[minute], s.low[minute], s.close[minute] = o, h, l, c
    return s


def test_tick_stop_fills_at_level_or_worse_at_a_gap():
    t = run(one_bar(1000, 1000, 970, 990), risk=cadence("tick"))
    assert (t[0].exit_reason, t[0].points) == ("trade_loss", -20)
    t = run(one_bar(960, 965, 955, 960), risk=dict(cadence("tick"), daily_loss={"enabled": False}))
    assert t[0].points == -40


def test_bar_touching_both_sides_depends_on_declared_path():
    s = one_bar(1000, 1110, 995, 1108)
    a = run(s, risk=cadence("tick"))
    b = run(s, risk=cadence("tick"), execution={"intrabar_path": "favourable_first"})
    assert a[0].exit_reason == "day_end"  # low, then high: the stop is never reached
    assert (b[0].exit_reason, b[0].points) == ("trailing_stop", 100)  # high, then low


def test_slippage_and_delay():
    s = session({61: 1003}, {})
    t = run(s, execution={"slippage_points": 1.0, "delay_minutes": 1})[0]
    assert (t.entry_minute, t.entry_price, t.exit_price, t.points) == (61, 1004, 1002, -2)


def test_charges_by_date():
    m = CostModel(True, 20, FUTURES)
    old = m.order(-1, 20000, 100, pd.Timestamp("2024-09-30").date())[1]
    new = m.order(-1, 20000, 100, pd.Timestamp("2026-04-01").date())[1]
    assert new - old == pytest.approx(2_000_000 * (0.0005 - 0.000125 - 1.18 * 0.0000017))


def minutes(days=6, seed=1):
    rng = np.random.default_rng(seed)
    out = []
    price = 20000.0
    for d in pd.bdate_range("2025-01-06", periods=days):
        close = price + rng.normal(0, 8, 375).cumsum()
        opens = np.r_[price, close[:-1]]
        out.append(pd.DataFrame({"ts": d + pd.to_timedelta(np.arange(555, 930), unit="min"), "open": opens,
                                 "high": np.maximum(opens, close) + 2, "low": np.minimum(opens, close) - 2,
                                 "close": close}))
        price = close[-1]
    return pd.concat(out, ignore_index=True)


def test_candles_and_sma():
    df = minutes(3)
    c = data.candles(df)
    assert len(c) == 39 and c.end.head(13).tolist() == list(range(30, 361, 30)) + [375]
    assert c.close[1] == df.close[59] and c.high[1] == df.high[30:60].max()
    s = data.build_sessions(df)
    assert [x.date for x in s] == [pd.Timestamp("2025-01-08")]  # day 2 still contains warm-up candles
    k = 26 + 1  # the 09:45 candle of day 3, used at 10:15
    assert s[0].signal[60] == np.sign(c.close[k] - c.close[k - 21:k + 1].mean())


def with_options(sessions):
    """Give each session made-up premiums that move half a point per index point."""
    for s in sessions:
        strikes = np.arange(19000, 21501, 50.0)
        ohlc = np.array([s.open, s.high, s.low, s.close]).T[None]
        gap = ohlc - strikes[:, None, None]
        s.options = OptionBook(strikes, np.stack([np.maximum(500 + gap / 2, 1),
                                                  np.maximum(500 - gap[..., [0, 2, 1, 3]] / 2, 1)]))
    return sessions


@pytest.mark.parametrize("instrument", ["futures", "short_atm_option"])
@pytest.mark.parametrize("c", ["tick", 1, 15])
def test_no_look_ahead(c, instrument):
    """Changing every price from some minute on must not change anything decided before it."""
    df = minutes()
    cut = pd.Timestamp("2025-01-10 12:07")
    other = df.copy()
    other.loc[other.ts >= cut, ["open", "high", "low", "close"]] += 500
    conf = config.override(config.load(), {"risk": cadence(c), "position": {"instrument": instrument}})
    a, b = (to_frame(Engine(conf).run(with_options(data.build_sessions(x)))) for x in (df, other))
    cols = ["strike", "entry_time", "entry_price", "side", "exit_time", "exit_price", "exit_reason"]
    a, b = a[a.exit_time < cut][cols], b[b.exit_time < cut][cols]
    assert len(a) > 2
    pd.testing.assert_frame_equal(a.reset_index(drop=True), b.reset_index(drop=True))


def test_validation_rejects_bad_data():
    df = minutes(1)
    assert data.validate(df)["sessions"] == 1
    with pytest.raises(ValueError):
        data.validate(pd.concat([df, df.tail(1)]))
    df.loc[5, "high"] = 1
    with pytest.raises(ValueError):
        data.validate(df)


def test_every_trade_accounts_for_its_money():
    f = to_frame(Engine(config.load()).run(with_options(data.build_sessions(minutes(20)))))
    assert np.allclose(f.net, f.gross_points * f.qty - f.costs)
    assert (f.date.value_counts() >= 1).all() and f.exit_reason.ne("").all()


def test_trailing_whipsaw_needs_a_new_best_price():
    s = session({70: 1120, 80: 1105, 100: 1118}, {})
    f = to_frame(run(s))
    assert not trailing(f, [s]).whipsaw_60[0]
    s = session({70: 1120, 80: 1105, 100: 1130}, {})
    r = trailing(to_frame(run(s)), [s])
    assert r.whipsaw_60[0] and r.whipsaw_15[0] and r.mfe_60[0] == 25


def test_unknown_setting_is_an_error():
    with pytest.raises(KeyError):
        config.override(config.load(), {"risk": {"typo": 1}})


# ---- selling options -------------------------------------------------------------------------------


def option_session(index_moves, signals, premium, missing=()):
    """premium: {(kind, strike): (start, {minute: new price})}"""
    s = session(index_moves, signals, start=20010.0)
    strikes = np.array(sorted({k for _, k in premium}), dtype=float)
    prices = np.full((2, len(strikes), 375, 4), np.nan)
    for (kind, strike), (p, moves) in premium.items():
        for i in range(375):
            p = moves.get(i, p)
            if i not in missing:
                prices[0 if kind == "call" else 1, list(strikes).index(strike), i] = p
    s.options = OptionBook(strikes, prices)
    return s


OPT = {"position": {"instrument": "short_atm_option"}}
ON_INDEX = {"trailing": {"basis": "index"}}


def test_bullish_sells_atm_put_and_flip_sells_atm_call_at_the_new_strike():
    s = option_session({85: 19920}, {m: -1 for m in range(90, 361, 30)},
                       {("put", 20000): (100, {85: 110}), ("call", 19900): (90, {200: 60})})
    t = run(s, **OPT)
    assert [(x.kind, x.strike, x.direction, x.entry_price, x.exit_price, x.points, x.exit_reason) for x in t] == [
        ("put", 20000, -1, 100, 110, -10, "sma_flip"), ("call", 19900, -1, 90, 60, 30, "day_end")]


def test_option_slippage_hurts_both_ways():
    s = option_session({}, {}, {("put", 20000): (100, {})})
    t = run(s, **OPT, execution={"slippage_points": 0.5})[0]
    assert (t.entry_price, t.exit_price, t.points, t.slippage_points) == (99.5, 100.5, -1, 1)


def test_trade_loss_is_on_the_premium():
    s = option_session({}, {}, {("put", 20000): (100, {62: 125})})
    assert run(s, **OPT)[0].exit_reason == "trade_loss"


def test_trailing_basis_index_or_premium():
    # The index gains 120 then falls back to 105 while the premium only falls from 100 to 60.
    s = option_session({70: 20130, 80: 20115}, {}, {("put", 20000): (100, {70: 60})})
    on_index = run(s, **OPT, risk=ON_INDEX)[0]
    assert (on_index.exit_reason, on_index.exit_minute, on_index.points) == ("trailing_stop", 90, 40)
    assert run(s, **OPT)[0].exit_reason == "day_end"


def test_tick_trailing_on_index_fills_at_the_matching_premium():
    s = option_session({62: 20130}, {}, {("put", 20000): (100, {62: 50})})
    # Minute 63: the index falls 40 while the premium rises 20. The stop, 110 up, is met a quarter of the way.
    s.open[63], s.high[63], s.low[63], s.close[63] = 20130, 20130, 20090, 20090
    s.options.prices[1, 0, 63] = [50, 70, 50, 70]
    risk = cadence("tick")
    risk["trailing"]["basis"] = "index"
    t = run(s, **OPT, risk=risk)[0]
    assert (t.exit_reason, t.exit_price) == ("trailing_stop", 55)


def test_entry_is_skipped_without_a_price_and_stale_exit_is_marked():
    e = Engine(cfg(**OPT))
    assert e.run([option_session({}, {}, {("put", 20000): (100, {})}, missing={60})]) == []
    assert e.skipped_entries == 1
    t = Engine(cfg(**OPT)).run([option_session({}, {}, {("put", 20000): (100, {})}, missing={360})])[0]
    assert t.stale_exit and t.exit_price == 100


def test_option_charges_are_on_premium():
    m = CostModel(True, 20)
    sell = m.order(-1, 100, 1300, pd.Timestamp("2026-05-01").date())[1]
    assert sell == pytest.approx(130000 * (0.0015 + 0.000001 + 0.0003553) + 0.18 * (20 + 130000 * 0.0003563))
