"""
v2-র মূল নিরাপত্তা/সঠিকতা test।   চালাতে:  python -m unittest discover -s tests -v
MetaTrader5 ছাড়াই চলে (FakeMT5 দিয়ে broker/bot-এর live path পরীক্ষা)।
"""
import os
import sys
import types
import unittest
from types import SimpleNamespace as NS

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

from instruments import offline_spec, base_symbol, round_lot_down  # noqa: E402
from risk.sizing import size_position  # noqa: E402
from strategy.trend import StrategyParams, compute_signals  # noqa: E402
from backtest.v2 import BTConfig, run_backtest, stats, pbo_cscv  # noqa: E402


def make_df(n=1500, seed=1, start=2000.0, vol=1.5, drift=0.0):
    rng = np.random.default_rng(seed)
    c = start + np.cumsum(rng.normal(drift, vol, n))
    o = np.r_[c[0], c[:-1]]
    h = np.maximum(o, c) + rng.uniform(0, vol, n)
    l = np.minimum(o, c) - rng.uniform(0, vol, n)
    t = pd.date_range("2026-01-05", periods=n, freq="15min", tz="UTC")
    return pd.DataFrame({"time": t, "open": o, "high": h, "low": l, "close": c})


class TestInstruments(unittest.TestCase):
    def test_suffix(self):
        self.assertEqual(base_symbol("XAUUSDm"), "XAUUSD")
        self.assertEqual(base_symbol("US30m"), "US30")
        self.assertEqual(offline_spec("XAGUSDm").contract_size, 5000)
        self.assertEqual(offline_spec("BTCUSDm").contract_size, 1)
        self.assertEqual(offline_spec("EURUSDm").contract_size, 100000)

    def test_round_down(self):
        s = offline_spec("XAUUSDm")
        self.assertEqual(round_lot_down(0.0199, s), 0.01)
        self.assertEqual(round_lot_down(0.25, s), 0.25)


class TestSizing(unittest.TestCase):
    def test_silver_not_20pct(self):
        # journal-এর ঘটনা: XAG, SL দূরত্ব 0.72, equity ~5000 => আগে 0.28 lot (~$1008 ঝুঁকি)
        r = size_position(5000, 0.005, 0.72, 68.0, offline_spec("XAGUSDm"), 50)
        self.assertFalse(r.ok)            # 0.01 lot-এও $36 > $25 => skip (আগে জোর করে নিত)
        r2 = size_position(20000, 0.005, 0.72, 68.0, offline_spec("XAGUSDm"), 200)
        self.assertTrue(r2.ok)
        self.assertLessEqual(r2.risk_usd, 100.0 + 1e-6)

    def test_gold(self):
        r = size_position(5000, 0.005, 5.0, 4400, offline_spec("XAUUSDm"), 50)
        self.assertTrue(r.ok)
        self.assertEqual(r.lot, 0.05)      # $25 / ($5*100) = 0.05
        self.assertAlmostEqual(r.risk_usd, 25.0)

    def test_jpy_conversion(self):
        r = size_position(10000, 0.01, 0.30, 150.0, offline_spec("USDJPYm"), None)
        # 1 lot-এ 0.30 নড়লে 30000 JPY = $200 => $100 ঝুঁকিতে 0.5 lot
        self.assertAlmostEqual(r.lot, 0.5)

    def test_hard_cap(self):
        r = size_position(1_000_000, 0.01, 5.0, 4400, offline_spec("XAUUSDm"), 50)
        self.assertLessEqual(r.risk_usd, 50.0)


class TestNoLookahead(unittest.TestCase):
    def test_future_change_does_not_change_past(self):
        df = make_df()
        p = StrategyParams(kind="donchian", lookback_h=12, stop_atr=2.0, use_session=False)
        a = compute_signals(df, p)
        df2 = df.copy()
        df2.loc[1200:, ["open", "high", "low", "close"]] *= 1.1
        b = compute_signals(df2, p)
        pd.testing.assert_frame_equal(a.iloc[:1200], b.iloc[:1200])

    def test_ema_kind(self):
        df = make_df()
        p = StrategyParams(kind="ema", lookback_h=12, use_session=False)
        s = compute_signals(df, p)
        self.assertFalse((s["long_entry"] & s["short_entry"]).any())


class TestBacktest(unittest.TestCase):
    def test_costs_hurt(self):
        df = make_df(3000, seed=3, drift=0.05)
        p = StrategyParams(kind="donchian", lookback_h=12, stop_atr=2.0, use_session=False)
        spec = offline_spec("XAUUSDm")
        a = stats(run_backtest(df, spec, p, BTConfig(initial_capital=100000)), 100000)
        b = stats(run_backtest(df, spec, p, BTConfig(initial_capital=100000, cost_mult=3)), 100000)
        self.assertGreater(a["trades"], 5)
        self.assertGreater(a["final"], b["final"])

    def test_risk_bounded_and_daily_limit(self):
        df = make_df(3000, seed=4)
        p = StrategyParams(kind="ema", lookback_h=3, stop_atr=1.0, use_session=False)
        cfg = BTConfig(initial_capital=100000, max_trades_per_day=2)
        r = run_backtest(df, offline_spec("XAUUSDm"), p, cfg)
        days = pd.Series([df["time"].iloc[t["entry_i"]].date() for t in r.trades])
        self.assertLessEqual(days.value_counts().max(), 2)
        for t in r.trades:  # equity ছোট হলেও ঝুঁকি risk_frac-এর বেশি নয় (মোটামুটি)
            self.assertLessEqual(t["risk_usd"], 100000 * 1.2 * cfg.risk_frac)

    def test_pbo_noise(self):
        rng = np.random.default_rng(0)
        m = pd.DataFrame(rng.normal(0, 0.01, (400, 10)))
        self.assertGreater(pbo_cscv(m), 0.2)   # খাঁটি noise => PBO বড়


# ───────────── Fake MetaTrader5 ─────────────
class FakeMT5(types.ModuleType):
    ORDER_TYPE_BUY, ORDER_TYPE_SELL = 0, 1
    TRADE_ACTION_DEAL, TRADE_ACTION_SLTP = 1, 6
    ORDER_FILLING_FOK, ORDER_FILLING_IOC, ORDER_FILLING_RETURN = 0, 1, 2
    ORDER_TIME_GTC = 0
    TRADE_RETCODE_DONE, TRADE_RETCODE_PLACED, TRADE_RETCODE_INVALID_FILL = 10009, 10008, 10030
    ACCOUNT_TRADE_MODE_DEMO, ACCOUNT_TRADE_MODE_REAL = 0, 2
    TIMEFRAME_M15 = 15
    TIMEFRAME_H1 = 16385

    def __init__(self, demo=True, filling_ok=(1,)):
        super().__init__("MetaTrader5")
        self.demo = demo
        self.filling_ok = filling_ok
        self.pos = []
        self.sent = []
        self.next_ticket = 100
        self.bars = {}

    def initialize(self, **k): return True
    def login(self, *a, **k): return True
    def shutdown(self): pass
    def last_error(self): return (0, "ok")
    def terminal_info(self): return NS(trade_allowed=True)
    def symbol_select(self, s, on): return True

    def account_info(self):
        return NS(login=1, balance=5000.0, equity=5000.0, currency="USD",
                  trade_mode=self.ACCOUNT_TRADE_MODE_DEMO if self.demo else self.ACCOUNT_TRADE_MODE_REAL)

    def symbol_info(self, s):
        cs = offline_spec(s).contract_size
        return NS(point=0.01, digits=2, volume_min=0.01, volume_step=0.01, volume_max=50,
                  trade_contract_size=cs, trade_tick_size=0.01, spread=20,
                  currency_profit="USD", trade_stops_level=0, filling_mode=2, visible=True)

    def symbol_info_tick(self, s): return NS(bid=100.0, ask=100.2)

    def positions_get(self, symbol=None):
        return tuple(p for p in self.pos if symbol is None or p.symbol == symbol)

    def order_check(self, req):
        ok = req.get("type_filling") in self.filling_ok or req["action"] != self.TRADE_ACTION_DEAL
        return NS(retcode=0 if ok else self.TRADE_RETCODE_INVALID_FILL, comment="")

    def order_send(self, req):
        self.sent.append(dict(req))
        if req["action"] == self.TRADE_ACTION_DEAL and "position" in req:
            self.pos = [p for p in self.pos if p.ticket != req["position"]]
        elif req["action"] == self.TRADE_ACTION_DEAL:
            self.next_ticket += 1
            self.pos.append(NS(ticket=self.next_ticket, symbol=req["symbol"], magic=req["magic"],
                               type=req["type"], volume=req["volume"], price_open=req["price"],
                               sl=req["sl"], tp=req["tp"]))
        return NS(retcode=self.TRADE_RETCODE_DONE, price=req.get("price"))

    def order_calc_profit(self, otype, sym, vol, a, b):
        cs = offline_spec(sym).contract_size
        return (b - a) * cs * vol if otype == self.ORDER_TYPE_BUY else (a - b) * cs * vol

    def history_deals_get(self, **k): return ()

    def copy_rates_from_pos(self, sym, tf, start, n):
        df = self.bars[sym]
        end = len(df) - start
        part = df.iloc[max(0, end - n):end]
        arr = np.zeros(len(part), dtype=[("time", "i8"), ("open", "f8"), ("high", "f8"),
                                         ("low", "f8"), ("close", "f8")])
        epoch = pd.Timestamp("1970-01-01", tz="UTC")
        arr["time"] = ((part["time"] - epoch).dt.total_seconds()).astype("int64")
        for c in ("open", "high", "low", "close"):
            arr[c] = part[c].to_numpy()
        return arr


def _with_fake(fake):
    sys.modules["MetaTrader5"] = fake
    from settings import CONFIG
    CONFIG.exec.dry_run = False
    CONFIG.mt5.path = ""
    return CONFIG


class TestBroker(unittest.TestCase):
    def tearDown(self):
        sys.modules.pop("MetaTrader5", None)
        from settings import CONFIG
        CONFIG.exec.dry_run = True

    def test_real_account_refused(self):
        _with_fake(FakeMT5(demo=False))
        from execution.broker import Broker
        self.assertFalse(Broker(magic=1, require_demo=True).connect(["XAUUSDm"]))

    def test_multi_symbol_counts_and_close_all(self):
        fake = FakeMT5()
        _with_fake(fake)
        from execution.broker import Broker
        b = Broker(magic=7, require_demo=True)
        self.assertTrue(b.connect(["XAUUSDm", "BTCUSDm"]))
        self.assertTrue(b.market_order("XAUUSDm", "BUY", 0.05, 5.0))
        self.assertTrue(b.market_order("BTCUSDm", "SELL", 0.01, 500.0))
        fake.pos.append(NS(ticket=1, symbol="XAUUSDm", magic=999, type=0, volume=1,
                           price_open=1, sl=0, tp=0))   # অন্য bot/manual trade
        self.assertEqual(b.open_trades(), 2)            # সব symbol, শুধু নিজের magic
        self.assertEqual(b.open_trades("BTCUSDm"), 1)
        self.assertEqual(b.close_all(), 2)               # দুই symbol-ই বন্ধ
        self.assertEqual(len(fake.pos), 1)               # manual trade অক্ষত

    def test_filling_fallback(self):
        fake = FakeMT5(filling_ok=(2,))                  # শুধু RETURN সমর্থিত
        _with_fake(fake)
        from execution.broker import Broker
        b = Broker(magic=7)
        b.connect(["XAUUSDm"])
        self.assertTrue(b.market_order("XAUUSDm", "BUY", 0.01, 5.0))
        self.assertEqual(fake.sent[-1]["type_filling"], 2)

    def test_volume_rounding(self):
        fake = FakeMT5()
        _with_fake(fake)
        from execution.broker import Broker
        b = Broker(magic=7)
        b.connect(["XAUUSDm"])
        self.assertFalse(b.market_order("XAUUSDm", "BUY", 0.004, 5.0))   # < min lot
        b.market_order("XAUUSDm", "BUY", 0.0379, 5.0)
        self.assertAlmostEqual(fake.sent[-1]["volume"], 0.03)


class TestBotReplay(unittest.TestCase):
    """FakeMT5-তে bar-by-bar replay: এক symbol-এ ১টার বেশি position নয়, SL কখনো ঢিলা নয়।"""
    def tearDown(self):
        sys.modules.pop("MetaTrader5", None)
        from settings import CONFIG
        CONFIG.exec.dry_run = True

    def test_replay(self):
        import tempfile
        fake = FakeMT5()
        CONFIG = _with_fake(fake)
        CONFIG.notify.enabled = False
        full = make_df(1400, seed=5, drift=0.08)
        full["time"] = pd.date_range("2026-01-05 07:00", periods=len(full), freq="15min", tz="UTC")
        import bot as botmod
        botmod.B.state_file = os.path.join(tempfile.mkdtemp(), "st.json")
        botmod.B.news_fail_closed = False
        botmod.B.max_risk_usd = 1e9
        botmod.B.timeframe = "M15"                 # এই replay M15 bar-এ
        fake.account_info = lambda: NS(login=1, balance=1e6, equity=1e6, currency="USD",
                                       trade_mode=0)
        fake.symbol_info_tick = lambda s: NS(bid=float(fake.bars[s]["close"].iloc[-1]),
                                             ask=float(fake.bars[s]["close"].iloc[-1]) + 0.2)
        botmod.B.shadow_symbols = ("XAUUSDm",)
        b = botmod.Bot()
        tmpd = tempfile.mkdtemp()
        from learning.shadow import ShadowLearner
        b.shadow = ShadowLearner(trades_csv=os.path.join(tmpd, "t.csv"),
                                 state_json=os.path.join(tmpd, "s.json"))
        b.per_symbol = {}
        b.params = StrategyParams(kind="ema", lookback_h=6, stop_atr=2.0, use_session=False)
        b.news.ok = lambda now: (True, "")
        b.control_flags = lambda: ({"XAUUSDm"}, False)
        botmod.B.symbols = ("XAUUSDm",)
        fake.bars["XAUUSDm"] = full.iloc[:400].copy()
        self.assertTrue(b.start())
        last_sl = {}
        for i in range(400, 1400):
            fake.bars["XAUUSDm"] = full.iloc[:i].copy()
            b.step()
            mine = [p for p in fake.pos if p.magic == botmod.B.magic]
            self.assertLessEqual(len(mine), 1)
            for p in mine:
                if p.ticket in last_sl:
                    prev = last_sl[p.ticket]
                    self.assertTrue(p.sl >= prev if p.type == 0 else p.sl <= prev)
                last_sl[p.ticket] = p.sl
            for req in fake.sent:
                if req["action"] == fake.TRADE_ACTION_SLTP:
                    for p in fake.pos:
                        if p.ticket == req["position"]:
                            p.sl = req["sl"]
        opens = [r for r in fake.sent if r["action"] == 1 and "position" not in r]
        self.assertGreater(len(opens), 0)
        self.assertTrue(all(r["magic"] == botmod.B.magic for r in opens))
        self.assertTrue(os.path.exists(os.path.join(tmpd, "t.csv")))   # shadow data জমেছে
        self.assertEqual(fake.sent and all("position" in r or r["action"] != 1 or
                         r["magic"] == botmod.B.magic for r in fake.sent), True)


class TestLearning(unittest.TestCase):
    def _trades(self, mean, n=120, sym="XAUUSDm", cfg="donchian-L24h-S3", seed=0):
        rng = np.random.default_rng(seed)
        t = pd.date_range("2026-01-01", periods=n, freq="12h", tz="UTC")
        return pd.DataFrame({"symbol": sym, "config": cfg, "exit_time": t,
                             "r_net": rng.normal(mean, 1.0, n), "source": "forward"})

    def test_noise_not_promoted(self):
        from learning.learn import evaluate
        tr = pd.concat([self._trades(0.0, cfg=p.label(), seed=i)
                        for i, p in enumerate(__import__("strategy.trend").trend.PARAM_GRID)])
        tab, tc = evaluate(tr, n_tested=120)
        self.assertGreater(tc, 3.0)
        self.assertEqual(int(tab["pass"].sum()), 0)   # খাঁটি ভাগ্য => কিছুই promote নয়

    def test_real_edge_promoted_then_demoted(self):
        from learning.learn import evaluate, decide
        good = self._trades(0.6, n=150, seed=1)
        tab, _ = evaluate(good, n_tested=120)
        self.assertTrue(bool(tab["pass"].iloc[0]))
        cfg, ch = decide(tab, {})
        self.assertIn("XAUUSDm", cfg["per_symbol"])
        bad = pd.concat([good, self._trades(-1.0, n=60, seed=2).assign(
            exit_time=pd.date_range("2026-04-20", periods=60, freq="12h", tz="UTC"))])
        tab2, _ = evaluate(bad, n_tested=120)
        cfg2, ch2 = decide(tab2, cfg)
        self.assertNotIn("XAUUSDm", cfg2["per_symbol"])   # খারাপ হলে নিজে বাদ

    def test_too_few_days_not_promoted(self):
        from learning.learn import evaluate
        tr = self._trades(0.8, n=60)
        tr["exit_time"] = pd.date_range("2026-01-01", periods=60, freq="1h", tz="UTC")
        tab, _ = evaluate(tr, n_tested=120)
        self.assertFalse(bool(tab["pass"].iloc[0]))       # ৩০ দিনের কম

    def _pool(self, cfg_means: dict, n_per=40, syms=10, seed=0):
        rng = np.random.default_rng(seed)
        out = []
        for ci, (cfg, mu) in enumerate(cfg_means.items()):
            for si in range(syms):
                t = pd.date_range("2026-01-01", periods=n_per, freq="2D", tz="UTC") + \
                    pd.Timedelta(hours=si)
                out.append(pd.DataFrame({"symbol": f"S{si}", "config": cfg, "exit_time": t,
                                         "r_net": rng.normal(mu, 1.0, n_per),
                                         "source": "forward"}))
        return pd.concat(out, ignore_index=True)

    def test_holm(self):
        from learning.learn import holm_reject
        r = holm_reject(np.array([0.001, 0.02, 0.04, 0.5]), 0.05)
        self.assertEqual(list(r), [True, False, False, False])   # 0.02 > 0.05/3
        r = holm_reject(np.array([0.001, 0.012, 0.02, 0.5]), 0.05)
        self.assertEqual(list(r), [True, True, True, False])     # step-down

    def test_pooled_noise_not_promoted(self):
        from learning.learn import evaluate_v2
        from strategy.trend import PARAM_GRID
        tr = self._pool({p.label(): 0.0 for p in PARAM_GRID}, seed=3)
        pairs, pooled = evaluate_v2(tr, n_symbols=10)
        self.assertEqual(int(pairs["pass"].sum()) + int(pooled["pass"].sum()), 0)

    def test_pooled_edge_becomes_default(self):
        from learning.learn import evaluate_v2, decide
        from strategy.trend import PARAM_GRID
        means = {p.label(): 0.0 for p in PARAM_GRID}
        means["donchian-L48h-S2"] = 0.35        # প্রতি জোড়ায় দুর্বল, মিলিয়ে শক্ত
        tr = self._pool(means, seed=4)
        pairs, pooled = evaluate_v2(tr, n_symbols=10)
        self.assertEqual(int(pairs["pass"].sum()), 0)      # একা কোনো জোড়া প্রমাণ নয়
        self.assertTrue(bool(pooled.iloc[0]["pass"]))
        self.assertEqual(pooled.iloc[0]["config"], "donchian-L48h-S2")
        cfg, ch = decide(pairs, {}, pooled)
        self.assertEqual(cfg["default"]["lookback_h"], 48)
        # পরে খারাপ => default বাদ
        bad = self._pool({"donchian-L48h-S2": -0.8}, n_per=12, seed=5)
        bad["exit_time"] = bad["exit_time"] + pd.Timedelta(days=100)
        pairs2, pooled2 = evaluate_v2(pd.concat([tr, bad]), n_symbols=10)
        cfg2, _ = decide(pairs2, cfg, pooled2)
        self.assertNotIn("default", cfg2)

    def test_pooled_needs_breadth(self):
        from learning.learn import evaluate_v2
        means = {"donchian-L48h-S2": 0.0}
        tr = self._pool(means, n_per=60, seed=6)
        m = tr["symbol"].isin(["S0", "S1"])
        tr.loc[m, "r_net"] += 2.0                # শুধু ২টা symbol-এর ভাগ্য
        _, pooled = evaluate_v2(tr, n_symbols=10)
        self.assertFalse(bool(pooled.iloc[0]["pass"]))

    def test_account_costs_ordered(self):
        from instruments import offline_spec
        for sym in ("XAUUSDm", "EURUSDm"):
            c = {}
            for acc in ("standard", "pro", "raw"):
                s = offline_spec(sym, account=acc)
                c[acc] = s.spread + 2 * s.commission_per_lot_side / s.contract_size
            self.assertGreater(c["standard"], c["pro"])
            self.assertGreaterEqual(c["pro"] + 1e-12, c["raw"])

    def test_shadow_matches_trend(self):
        import tempfile
        from learning.shadow import ShadowLearner, backfill
        d = tempfile.mkdtemp()
        df = make_df(3000, seed=7, drift=0.15)
        p = StrategyParams(kind="donchian", lookback_h=12, stop_atr=2.0, use_session=False)
        sl = ShadowLearner(grid=(p,), trades_csv=os.path.join(d, "t.csv"),
                           state_json=os.path.join(d, "s.json"))
        n = backfill("XAUUSDm", df, sl)
        self.assertGreater(n, 5)
        tr = pd.read_csv(os.path.join(d, "t.csv"))
        self.assertGreater(tr["r_net"].mean(), 0)          # শক্ত uptrend => লাভ
        self.assertTrue((tr["r_cost"] > 0).all())          # খরচ সবসময় বাদ


class TestResearchRound3(unittest.TestCase):
    def test_grid(self):
        from strategy.trend import PARAM_GRID, DEFAULT_PARAMS
        labels = [p.label() for p in PARAM_GRID]
        self.assertEqual(len(labels), len(set(labels)))           # learning-এ label অনন্য
        self.assertEqual(len(PARAM_GRID), 16)
        self.assertEqual(labels[:2], ["donchian-L12h-S2", "donchian-L12h-S3"])   # পুরোনো ক্রম
        self.assertIn(DEFAULT_PARAMS, PARAM_GRID)

    def test_resample_closed(self):
        from strategy.trend import resample_closed
        df = make_df(4 * 10 + 2, seed=1)
        df["time"] = pd.date_range("2026-01-05 00:00", periods=len(df), freq="15min", tz="UTC")
        h1 = resample_closed(df, "H1")
        self.assertEqual(len(h1), 10)                 # শেষ অসম্পূর্ণ ঘণ্টা বাদ
        self.assertAlmostEqual(h1["high"].iloc[0], df["high"].iloc[:4].max())
        self.assertAlmostEqual(h1["close"].iloc[-1], df["close"].iloc[39])
        self.assertIs(resample_closed(h1, "H1"), h1)  # ইতিমধ্যে H1 => অপরিবর্তিত

    def test_lab_cost_frac(self):
        from research.strategy_lab import Signals, simulate
        n = 5
        t = pd.date_range("2026-01-05", periods=n, freq="1h", tz="UTC")
        df = pd.DataFrame({"time": t, "open": [1000.0] * n, "high": [1000.5] * n,
                           "low": [999.5] * n, "close": [1000.0] * n})
        z = np.zeros(n, bool)
        sig = Signals(np.array([1, 0, 0, 0, 0]), np.full(n, 10.0), z, z, np.ones(n))
        tr = simulate(df, sig, cost=0.0, cost_frac=0.001)        # দামের 0.1% = 1.0
        self.assertAlmostEqual(tr["r_cost"].iloc[0], 0.1)        # 1.0 / risk 10

    def test_lab_sim_worst_case(self):
        from research.strategy_lab import Signals, simulate
        n = 6
        t = pd.date_range("2026-01-05", periods=n, freq="1h", tz="UTC")
        df = pd.DataFrame({"time": t, "open": [100.0] * n, "high": [100.5] * n,
                           "low": [99.5] * n, "close": [100.0] * n})
        df.loc[2, ["high", "low"]] = [103.0, 98.0]   # একই bar-এ stop ও target দুটোই
        ent = np.array([1, 0, 0, 0, 0, 0]); z = np.zeros(n, bool)
        sig = Signals(ent, np.full(n, 1.0), z, z, np.ones(n), target_r=2.0)
        tr = simulate(df, sig, cost=0.1)
        self.assertEqual(len(tr), 1)
        self.assertAlmostEqual(tr["r_gross"].iloc[0], -1.0)      # আগে stop ধরা হয়
        self.assertAlmostEqual(tr["r_net"].iloc[0], -1.1)        # খরচ বাদ


class TestTelegramSecurity(unittest.TestCase):
    def test_no_autodetect(self):
        from settings import CONFIG
        from utils import notifier
        old = CONFIG.notify.chat_id
        CONFIG.notify.chat_id = ""
        try:
            self.assertEqual(notifier.auto_detect_chat_id(), "")
        finally:
            CONFIG.notify.chat_id = old


if __name__ == "__main__":
    unittest.main()
