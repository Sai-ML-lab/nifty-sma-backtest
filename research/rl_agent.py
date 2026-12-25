"""Reinforcement learning on the ATM option-selling strategy (offline, fitted Q-iteration).

Every 15 minutes from 10:15 to 15:00 the agent chooses: no position, short ATM put, or short ATM call. Square-off is at
15:15. It keeps the strategy's 2% trade stop and 5% daily limit, and pays the same slippage and charges.

It sees only quantities the strategy already uses: time, days to expiry, distance from the 22 SMA, how long price has
been on that side, option premium, and its own position. No new indicators.

Our orders do not move the market, so the outcome of every action is known in the historical data. Training therefore
learns from all three actions in each state instead of exploring at random.

Walk-forward: retrained every quarter on all earlier days, then run on the next quarter. Days from LOCKBOX on are
only scored with --final, after every design choice has been made on earlier days.
"""
import os
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

os.environ.setdefault("OMP_NUM_THREADS", "1")
from sklearn.ensemble import HistGradientBoostingRegressor  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from nifty_sma import config, data  # noqa: E402
from nifty_sma.costs import GST, OPTIONS, SEBI, rate  # noqa: E402

START, FIRST_TEST, LOCKBOX, END = map(np.datetime64, ("2021-11-17", "2022-11-14", "2025-11-14", "2026-11-14"))
QTY, CAPITAL, SLIP = 1300, 3_200_000, 0.5
STOP, DAY_LIMIT = 0.02 * CAPITAL / QTY, 0.05 * CAPITAL / QTY  # points
STEPS = np.arange(60, 361, 15)  # decisions at the first 20, square-off at the last
K = len(STEPS) - 1
SIDES = (1, -1)  # index 0: short put (bullish), index 1: short call (bearish)
FLAT, PUT, CALL = 0, 1, 2


def days_to_expiry(dates: list) -> np.ndarray:
    """Trading days to the weekly expiry: Thursday, or Tuesday from September 2025; the day before if a holiday."""
    days = pd.DatetimeIndex(dates)
    out = np.zeros(len(days), int)
    for i, d in enumerate(days):
        for shift in range(14):
            e = d + pd.Timedelta(days=shift)
            if e.dayofweek == (1 if e >= pd.Timestamp("2025-09-01") else 3):
                j = days.searchsorted(e, side="right") - 1
                if j >= i:
                    out[i] = j - i
                    break
    return out


class Market:
    """Everything needed to price any action on any day, as arrays."""

    def __init__(self, sessions: list, candles: pd.DataFrame):
        n = len(sessions)
        self.dates = np.array([s.date for s in sessions], dtype="datetime64[D]")
        self.dte = days_to_expiry(list(self.dates))
        shape = (n, 2, K, K + 1)  # day, side, entry step, step
        self.mark = np.full(shape, np.nan)  # option price at each step
        self.stop_fill = np.full(shape, np.nan)  # price if the 2% stop is hit between this step and the next
        self.base = np.zeros((n, K, 4))
        self.signal = np.zeros((n, K), int)
        self.sell_rate, self.buy_rate = np.zeros(n), np.zeros(n)
        by_day = {d: g for d, g in candles.groupby("day")}
        for i, s in enumerate(sessions):
            on = s.date.date()
            common = (rate(OPTIONS["exchange"], on) + SEBI) * (1 + GST)
            self.sell_rate[i] = common + rate(OPTIONS["stt_sell"], on)
            self.buy_rate[i] = common + OPTIONS["stamp_buy"]
            c = by_day[s.date].set_index("end")
            for k in range(K):
                m = STEPS[k]
                spot = s.close[m - 1]
                last = c.loc[c.index[c.index <= m][-1]]
                strike = round(spot / 50) * 50
                self.signal[i, k] = last.side
                total = 0.0
                for b, kind in enumerate((data.PUT, data.CALL)):
                    q = s.candles(kind, strike)
                    if q is None or not q[4][m]:
                        continue
                    o, h = np.array(q[0]), np.array(q[1])
                    self.mark[i, b, k, k:] = o[STEPS[k:]]
                    total += q[3][m - 1] if q[3][m - 1] == q[3][m - 1] else o[m]
                    level = o[m] - SLIP + STOP
                    hit = np.flatnonzero(h[m:360] >= level)
                    if len(hit):
                        j = m + hit[0]
                        self.stop_fill[i, b, k, (j - 60) // 15] = max(o[j], level) if j > m else level
                self.base[i, k] = (spot / last.sma - 1) * 100, last.run * last.side, total / spot * 100, last.gap * 100
        self.fee = 20 * (1 + GST) / QTY

    def sell_cost(self, d, p):
        return SLIP + self.fee + p * self.sell_rate[d]

    def buy_cost(self, d, p):
        return SLIP + self.fee + p * self.buy_rate[d]

    def features(self, d, k, pos, e):
        """pos: 0 flat, 1 short put, 2 short call. e: entry step, ignored when flat."""
        held = pos > 0
        b = np.where(held, pos - 1, 0)
        price = np.where(held, self.mark[d, b, e, k], 0.0)
        gain = np.where(held, self.mark[d, b, e, e] - price, 0.0)
        side = np.select([pos == PUT, pos == CALL], [1, -1], 0)
        return np.column_stack([k, self.dte[d], self.base[d, k], side, price, gain, np.where(held, k - e, 0)])

    def step(self, d, k, pos, e, action):
        """Take an action at step k. Returns points earned up to step k+1, and the next position and entry step."""
        held = pos > 0
        same = held & (action == pos)
        b_old = np.where(held, pos - 1, 0)
        now = self.mark[d, b_old, e, k]
        r = np.where(held & ~same, -self.buy_cost(d, now), 0.0)
        opening = (action > 0) & ~same
        b, e2 = np.where(action > 0, action - 1, 0), np.where(opening, k, e)
        price = self.mark[d, b, np.minimum(e2, K - 1), k]
        opening &= np.isfinite(price)  # no quote, no trade
        active = same | opening
        r = r - np.where(opening, self.sell_cost(d, price), 0.0)
        fill = self.stop_fill[d, b, e2, k]
        stopped = active & np.isfinite(fill)
        end = np.where(stopped, fill, self.mark[d, b, e2, k + 1])
        r = r + np.where(active, price - end, 0.0)
        r = r - np.where(active & (stopped | (k + 1 == K)), self.buy_cost(d, end), 0.0)
        alive = active & ~stopped & (k + 1 < K)
        return r, np.where(alive, action, FLAT), np.where(alive, e2, 0)


def load_market() -> Market:
    cfg = config.load()
    minutes = data.load_minutes(config.ROOT / cfg["data"]["root"])
    minutes = minutes[(minutes.ts >= "2021-09-01") & (minutes.ts < str(END))].reset_index(drop=True)
    sessions = [s for s in data.build_sessions(minutes, 30, 22, 60) if START <= np.datetime64(s.date) < END]
    data.attach_options(sessions, config.ROOT / cfg["data"]["options"])
    c = data.candles(data.regular_days(minutes), 30)
    c["sma"] = c.close.rolling(22).mean()
    c["gap"] = c.close / c.sma - 1
    c["side"] = np.sign(c.gap.round(9)).replace(0, np.nan).ffill().fillna(0).astype(int)
    c["run"] = c.groupby((c.side != c.side.shift()).cumsum()).cumcount() + 1
    return Market([s for s in sessions if s.options], c)


def sample_states(mk: Market, days: np.ndarray, rng, held_per_step: int = 4):
    """Every flat state, plus random reachable positions at each step."""
    d, k = (x.ravel() for x in np.meshgrid(days, np.arange(K), indexing="ij"))
    parts = [(d, k, np.zeros_like(d), np.zeros_like(d))]
    for _ in range(held_per_step):
        m = k > 0
        dd, kk = d[m], k[m]
        pos, e = rng.integers(1, 3, len(dd)), (rng.random(len(dd)) * kk).astype(int)
        stopped = np.isfinite(mk.stop_fill[dd, pos - 1, e]) & (np.arange(K + 1)[None] < kk[:, None])
        ok = np.isfinite(mk.mark[dd, pos - 1, e, kk]) & ~stopped.any(axis=1)
        parts.append((dd[ok], kk[ok], pos[ok], e[ok]))
    return tuple(np.concatenate(x) for x in zip(*parts))


def allowed(mk: Market, d, k, side_only: bool) -> np.ndarray:
    """Penalty per action. With side_only the agent may trade the SMA side or stay out, never trade against it."""
    out = np.zeros((len(d), 3))
    if side_only:
        sig = mk.signal[d, k]
        out[sig < 0, PUT] = out[sig > 0, CALL] = -1e9
    return out


def train(mk: Market, days: np.ndarray, seed: int, leaf: int, side_only: bool, rounds: int = 12) -> list:
    """Fitted Q-iteration: each round looks one more 15-minute step ahead."""
    rng = np.random.default_rng(seed)
    s = sample_states(mk, days, rng)
    x = mk.features(*s)
    outcomes = [mk.step(*s, np.full(len(s[0]), a)) for a in range(3)]
    last = s[1] + 1 >= K
    can = allowed(mk, s[0], np.minimum(s[1] + 1, K - 1), side_only).T
    nexts = [mk.features(s[0], np.minimum(s[1] + 1, K - 1), p, e) for _, p, e in outcomes]
    models = None
    for _ in range(rounds):
        value = [np.zeros(len(last)) if models is None else np.max([m.predict(nx) + can[a] for a, m in enumerate(models)], axis=0)
                 for nx in nexts]
        models = [HistGradientBoostingRegressor(max_iter=60, max_depth=3, learning_rate=0.08, min_samples_leaf=leaf,
                                                l2_regularization=10, early_stopping=False, random_state=seed)
                  .fit(x, outcomes[a][0] + np.where(last, 0.0, value[a])) for a in range(3)]
    return models


def play(mk: Market, days: np.ndarray, choose) -> np.ndarray:
    """Run a policy one step at a time. Returns net points per day and trades per day."""
    n = len(days)
    pos, e, total = np.zeros(n, int), np.zeros(n, int), np.zeros(n)
    trades, locked = np.zeros(n, int), np.zeros(n, bool)
    for k in range(K):
        kk = np.full(n, k)
        locked |= total <= -DAY_LIMIT  # checked every 15 minutes, on realised and open P&L
        a = np.where(locked, FLAT, choose(kk, pos, e))
        trades += (a > 0) & (a != pos)
        r, pos, e = mk.step(days, kk, pos, e, a)
        total += r
    return np.column_stack([total, trades])


def follow_signal(mk: Market, days: np.ndarray):
    """The original rule in this simulator: trade the SMA side, re-enter only after a fresh cross."""
    last = np.zeros(len(days), int)

    def choose(k, pos, e):
        sig = mk.signal[days, k[0]]
        fresh = sig != last
        last[:] = sig
        want = np.where(sig > 0, PUT, CALL)
        return np.where(pos > 0, want, np.where(fresh, want, FLAT))
    return choose


MARKET = None


def fold(args) -> tuple:
    start, stop, leaf, seeds, side_only = args
    mk = MARKET
    train_days = np.flatnonzero(mk.dates < start)
    test_days = np.flatnonzero((mk.dates >= start) & (mk.dates < stop))
    agents = [train(mk, train_days, s, leaf, side_only) for s in range(seeds)]

    def policy(days):
        def choose(k, pos, e):
            x = mk.features(days, k, pos, e)
            q = np.mean([[m.predict(x) for m in ag] for ag in agents], axis=0)
            return (q + allowed(mk, days, k, side_only).T).argmax(axis=0)
        return choose
    return test_days, play(mk, test_days, policy(test_days)), play(mk, train_days, policy(train_days))[:, 0].mean()


def report(name: str, pts: np.ndarray, trades: np.ndarray) -> None:
    lakh = pts * QTY / 1e5
    eq = np.cumsum(lakh)
    dd = (np.maximum.accumulate(np.r_[0, eq])[1:] - eq).max()
    t = pts.mean() / pts.std() * np.sqrt(len(pts))
    print(f"{name:34s} {pts.mean():6.2f} pts/day  t={t:5.2f}  net {eq[-1]:7.1f} lakh  drawdown {dd:5.1f}  trades/day {trades.mean():.2f}")


def main() -> None:
    global MARKET
    final = "--final" in sys.argv
    side_only = "--side-only" in sys.argv
    leaves = [int(a) for a in sys.argv[1:] if a.isdigit()] or [2000]
    mk = MARKET = load_market()
    end = END if final else LOCKBOX
    test = np.flatnonzero((mk.dates >= FIRST_TEST) & (mk.dates < end))
    sig = play(mk, test, follow_signal(mk, test))
    report("SMA rule, 15-min simulator", *sig.T)
    saved = {"dates": mk.dates[test], "sma_rule": sig[:, 0]}
    edges = np.arange(FIRST_TEST.astype("datetime64[M]"), end.astype("datetime64[M]") + np.timedelta64(1, "M"),
                      np.timedelta64(3, "M")).astype("datetime64[D]") + np.timedelta64(13, "D")
    for leaf in leaves:
        jobs = [(a, b, leaf, 3, side_only) for a, b in zip(edges[:-1], edges[1:])]
        with ProcessPoolExecutor(max_workers=os.cpu_count()) as pool:
            res = list(pool.map(fold, jobs))
        days = np.concatenate([r[0] for r in res])
        out = np.concatenate([r[1] for r in res])
        assert np.array_equal(days, test)
        report(f"RL agent{', SMA side only' if side_only else ''}, leaf {leaf}", *out.T)
        print(f"{'':34s} {np.mean([r[2] for r in res]):6.2f} pts/day on its own training days")
        if final:
            for label, m in (("  before lockbox", mk.dates[test] < LOCKBOX), ("  lockbox year", mk.dates[test] >= LOCKBOX)):
                report(label + ", RL", *out[m].T)
                report(label + ", SMA rule", *sig[m].T)
        saved[f"rl_{leaf}"] = out[:, 0]
    if final:
        pd.DataFrame(saved).to_csv(config.ROOT / f"results/research/rl_daily{'_side_only' if side_only else ''}.csv", index=False, float_format="%.3f")


if __name__ == "__main__":
    main()
