import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "research"))
import rl_agent as rl  # noqa: E402

from tests.test_strategy import DAY, option_session  # noqa: E402

ALWAYS_PUT = lambda k, pos, e: np.full(len(k), rl.PUT)  # noqa: E731


def market(put_moves, side=1):
    s = option_session({}, {}, {("put", 20000): (100, put_moves), ("call", 20000): (100, {})})
    c = pd.DataFrame({"day": DAY, "end": range(30, 361, 30), "side": side, "sma": 20000.0, "gap": 0.0005, "run": 1})
    return rl.Market([s], c)


def points(mk, choose):
    return rl.play(mk, np.array([0]), choose)[0]


def test_held_position_earns_entry_minus_exit_less_costs():
    mk = market({200: 60})
    total, trades = points(mk, ALWAYS_PUT)
    assert trades == 1
    assert total == pytest.approx(40 - mk.sell_cost(0, 100) - mk.buy_cost(0, 60))


def test_stop_closes_at_the_two_percent_level():
    mk = market({62: 200, 63: 100})  # gaps through the stop, so it fills at the 200 open
    e = np.array([0])
    r, pos, _ = mk.step(e, e, e, e, np.array([rl.PUT]))
    assert pos[0] == rl.FLAT
    assert r[0] == pytest.approx(-100 - mk.sell_cost(0, 100) - mk.buy_cost(0, 200))


def test_agent_cannot_see_later_prices():
    a, b = market({}), market({200: 10})
    for k in range((200 - 60) // 15):
        x = [m.features(np.array([0, 0]), np.array([k, k]), np.array([0, 1]), np.array([0, 0])) for m in (a, b)]
        np.testing.assert_array_equal(*x)


def test_side_only_blocks_trading_against_the_sma():
    d = np.array([0])
    assert rl.allowed(market({}, side=1), d, d, True)[0].tolist() == [0, 0, -1e9]
    assert rl.allowed(market({}, side=-1), d, d, True)[0].tolist() == [0, -1e9, 0]


def test_original_rule_waits_for_a_fresh_cross_after_a_stop():
    mk = market({62: 200, 63: 100})
    assert points(mk, rl.follow_signal(mk, np.array([0])))[1] == 1
