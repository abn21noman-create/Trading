"""চালাও:  cd quotex_bot && python -m unittest discover -s tests -v   (ডাটা ডাউনলোড লাগে না)"""
import json
import os
import shutil
import subprocess
import sys
import unittest

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "research"))

from qx.feeds import ReplayFeed, drop_open_candle, find_payout, parse_candles  # noqa: E402
from qx.paper import Limits, PaperBook  # noqa: E402
from qx.payoff import breakeven, ev_per_dollar, min_payout_for, normalize_payout  # noqa: E402
from qx.signals import Signal, latest_signal, rsi_bb_rev  # noqa: E402
import binary_lab  # noqa: E402


def synth(n=3000, seed=1, start="2024-01-01 00:00"):
    rng = np.random.default_rng(seed)
    c = 100 + np.cumsum(rng.normal(0, 0.05, n))
    o = np.r_[c[0], c[:-1]]
    h = np.maximum(o, c) + 0.01
    l = np.minimum(o, c) - 0.01
    t = pd.date_range(start, periods=n, freq="1min")
    return pd.DataFrame(dict(time=t, open=o, high=h, low=l, close=c))


class TestPayoff(unittest.TestCase):
    def test_breakeven(self):
        self.assertAlmostEqual(breakeven(0.85), 0.5405, places=4)
        self.assertAlmostEqual(breakeven(0.92), 0.5208, places=4)
        self.assertAlmostEqual(ev_per_dollar(breakeven(0.8), 0.8), 0.0, places=12)
        self.assertAlmostEqual(min_payout_for(0.5358), 0.8664, places=3)
        self.assertEqual(normalize_payout("85%"), 0.85)
        self.assertEqual(normalize_payout(92), 0.92)
        self.assertEqual(normalize_payout(0.9), 0.9)


class TestSignals(unittest.TestCase):
    def test_matches_research_lab(self):
        df = synth(4000)
        a = rsi_bb_rev(df["close"].values)
        b = binary_lab.strategies(df)["rsi_bb_rev"]
        np.testing.assert_array_equal(a, b)
        self.assertGreater(np.abs(a).sum(), 10)

    def test_payout_gate(self):
        df = synth(4000)
        s = rsi_bb_rev(df["close"].values)
        i = int(np.flatnonzero(s)[5])
        win = df.iloc[: i + 1]
        self.assertIsNone(latest_signal("X", win, None))            # payout অজানা → নেই
        self.assertIsNone(latest_signal("X", win, 0.85))            # BE 54.1% > 53.5% → নেই
        sig = latest_signal("X", win, 0.92)
        self.assertIsNotNone(sig)
        self.assertEqual(sig.direction, "CALL" if s[i] > 0 else "PUT")
        self.assertGreater(sig.ev, 0)
        self.assertIsNone(latest_signal("X", win.tail(30), 0.92))   # কম ক্যান্ডেল


class TestFeeds(unittest.TestCase):
    def test_parse_variants(self):
        lst = [[1700000000, 1, 2, 0.5, 1.5], [1700000060, 1.5, 2, 1, 1.2]]
        d1 = parse_candles(lst)
        d2 = parse_candles({"candles": [{"time": 1700000000000, "open": 1, "high": 2, "low": .5, "close": 1.5}]})
        d3 = parse_candles({"data": {"candles": [{"t": "2023-11-14T22:13:20Z", "o": 1, "h": 2, "l": .5, "c": 1.5}]}})
        self.assertEqual(len(d1), 2)
        self.assertEqual(d1.time.iloc[0], d2.time.iloc[0])
        self.assertEqual(d2.time.iloc[0], d3.time.iloc[0])
        with self.assertRaises(ValueError):
            parse_candles("oops")

    def test_find_payout(self):
        js = {"pairs": [{"symbol": "EURUSD", "payout": 87}, {"symbol": "XAUUSD", "profit": "0.91"}]}
        self.assertEqual(find_payout(js, "EURUSD"), 0.87)
        self.assertEqual(find_payout(js, "XAUUSD"), 0.91)
        self.assertIsNone(find_payout(js, "BTCUSD"))
        self.assertEqual(find_payout({"EURUSD": 85}, "EURUSD"), 0.85)

    def test_drop_open_candle(self):
        df = synth(5)
        now = df.time.iloc[-1] + pd.Timedelta(seconds=30)     # শেষ ক্যান্ডেল এখনো চলছে
        self.assertEqual(len(drop_open_candle(df, now)), 4)
        self.assertEqual(len(drop_open_candle(df, now + pd.Timedelta(seconds=30))), 5)

    def test_replay_no_lookahead(self):
        df = synth(200)
        f = ReplayFeed({"X": df}, start_index=100)
        c = f.closed_candles("X", 50)
        self.assertEqual(len(c), 50)
        self.assertLess(c.time.iloc[-1], f.now())
        self.assertEqual(c.time.iloc[-1], df.time.iloc[100])


def mk_sig(t, d="CALL", payout=0.9, E=3, sym="X"):
    return Signal(sym, d, t, 0.0, E, payout, 0.0)


class TestPaper(unittest.TestCase):
    def setUp(self):
        self.df = synth(100)
        self.now = self.df.time.iloc[-1] + pd.Timedelta(minutes=1)

    def test_entry_next_open_and_result(self):
        b = PaperBook()
        T = self.df.time.iloc[10]
        t = b.open(mk_sig(T, "CALL"), T)
        self.assertIsNone(t.entry)
        b.resolve("X", self.df, self.now)
        entry = self.df.open.iloc[11]
        exitp = self.df.close.iloc[13]
        self.assertEqual(t.entry, entry)
        self.assertEqual(t.exit, exitp)
        exp = "WIN" if exitp > entry else ("LOSS" if exitp < entry else "DRAW")
        self.assertEqual(t.status, exp)
        self.assertAlmostEqual(b.balance, 100 + t.pnl)

    def test_matches_lab_next_open(self):
        df = synth(3000, seed=3)
        sig = binary_lab.strategies(df)["rsi_bb_rev"]
        ii, dd, rr = binary_lab.simulate(df, sig, 3, entry="next_open")
        b = PaperBook(limits=Limits(max_trades_per_day=10**6, max_daily_loss=1e9, max_consec_losses=10**6))
        now = df.time.iloc[-1] + pd.Timedelta(minutes=1)
        for i, d in zip(ii, dd):
            b.open(mk_sig(df.time.iloc[i], "CALL" if d > 0 else "PUT"), df.time.iloc[i])
            b.resolve("X", df, now)
        got = [{"WIN": 1, "LOSS": -1, "DRAW": 0}[t.status] for t in b.trades]
        self.assertEqual(got, list(rr))

    def test_one_open_per_symbol(self):
        b = PaperBook()
        T = self.df.time.iloc[10]
        self.assertIsNotNone(b.open(mk_sig(T), T))
        self.assertIsNone(b.open(mk_sig(T + pd.Timedelta(minutes=1)), T))
        self.assertIsNotNone(b.open(mk_sig(T, sym="Y"), T))

    def test_consec_loss_stop(self):
        b = PaperBook(limits=Limits(max_consec_losses=2, max_daily_loss=100))
        T = self.df.time.iloc[10]
        for k in range(2):
            t = b.open(mk_sig(T + pd.Timedelta(minutes=5 * k)), T)
            t.status, t.pnl = "LOSS", -1
        ok, why = b.can_trade(T, "X")
        self.assertFalse(ok)
        self.assertIn("পরপর", why)
        # পরের দিন আবার চালু
        ok2, _ = b.can_trade(T + pd.Timedelta(days=1), "X")
        self.assertTrue(ok2)

    def test_daily_loss_limit(self):
        b = PaperBook(limits=Limits(max_daily_loss=2, max_consec_losses=99))
        T = self.df.time.iloc[10]
        for k in range(2):
            t = b.open(mk_sig(T + pd.Timedelta(minutes=5 * k)), T)
            t.status, t.pnl = "LOSS", -1
        self.assertFalse(b.can_trade(T, "X")[0])

    def test_void_on_gap(self):
        df = self.df.drop(index=[13]).reset_index(drop=True)       # এক্সপায়ারির ক্যান্ডেল নেই
        b = PaperBook()
        T = self.df.time.iloc[10]
        t = b.open(mk_sig(T), T)
        b.resolve("X", df, T + pd.Timedelta(minutes=4))
        self.assertEqual(t.status, "OPEN")
        b.resolve("X", df, T + pd.Timedelta(minutes=20))
        self.assertEqual(t.status, "VOID")
        self.assertEqual(b.balance, 100)

    def test_stats_verdict(self):
        b = PaperBook()
        st = b.stats()
        self.assertEqual(st["n"], 0)


NODE = shutil.which("node")
EXT_TEST = os.path.join(ROOT, "tests", "test_extension.js")


@unittest.skipUnless(NODE, "node নেই")
class TestExtensionParity(unittest.TestCase):
    """Chrome extension-এর JS লজিক Python গবেষণার সাথে হুবহু মেলে কি না।"""

    def _node(self, mode, payload):
        r = subprocess.run([NODE, EXT_TEST, mode], input=json.dumps(payload), capture_output=True,
                           text=True, check=True)
        return json.loads(r.stdout)

    def test_js_unit_and_end_to_end_simulation(self):
        """node unit টেস্ট + নকল Quotex পেজে পুরো extension (inject→core→model→content, স্ক্যানার সহ)।"""
        for f, env in (("test_extension.js", {}), ("sim_content.js", {}), ("sim_content.js", {"SIM_LOWLEVEL": "1"}),
                       ("sim_content.js", {"SIM_HISTBTN": "1"}), ("sim_content.js", {"SIM_GAP": "1"}), ("sim_content.js", {"SIM_DEEP": "1"})):
            r = subprocess.run([NODE, os.path.join(ROOT, "tests", f)], capture_output=True, text=True, timeout=300,
                               env={**os.environ, **env})
            self.assertEqual(r.returncode, 0, f + "\n" + r.stdout[-2000:] + r.stderr[-2000:])

    def test_signals_match_python(self):
        for seed in (1, 2, 3):
            df = synth(3000, seed=seed)
            js = np.array(self._node("--signals", {"close": df.close.tolist()}), dtype=float)
            np.testing.assert_array_equal(js, rsi_bb_rev(df.close.values))

    def test_features_and_model_match_python(self):
        from qx.features import FEATURES, Logit, compute
        df = synth(700, seed=11)
        # বাস্তব ধাঁচের OHLC: শরীর/উইক বৈচিত্র্য যাতে প্যাটার্নগুলো ঘটে
        rng = np.random.default_rng(4)
        df["high"] = np.maximum(df.open, df.close) + rng.exponential(0.02, len(df))
        df["low"] = np.minimum(df.open, df.close) - rng.exponential(0.02, len(df))
        cs = [dict(t=int(t.timestamp()), o=o, h=h, l=l, c=c)
              for t, o, h, l, c in zip(df.time, df.open, df.high, df.low, df.close)]
        out = self._node("--features", {"candles": cs})
        F = compute(df)
        fired = 0
        for k in FEATURES:
            np.testing.assert_allclose(np.array(out["F"][k], float), F[k], rtol=1e-9, atol=1e-9, err_msg=k)
            fired += int(np.abs(F[k]).sum() > 0)
        self.assertEqual(fired, len(FEATURES))        # প্রতিটা প্যাটার্ন/ফিচার অন্তত একবার ঘটেছে
        with open(os.path.join(ROOT, "research", "next_candle_model.json")) as fh:
            m = json.load(fh)
        L = Logit(); L.mu, L.sd, L.w, L.b = (np.array(m["mu"]), np.array(m["sd"]), np.array(m["w"]), m["b"])
        np.testing.assert_allclose(np.array(out["p"]), L.prob_up(np.column_stack([F[k] for k in FEATURES])),
                                   rtol=1e-9, atol=1e-12)

    def test_features2_and_ensemble_match_python(self):
        from qx.features import Logit
        from qx.features2 import FEATURES2, compute as compute2
        from qx.gbm_export import prob as gbm_prob
        df = synth(900, seed=12)
        rng = np.random.default_rng(5)
        df["high"] = np.maximum(df.open, df.close) + rng.exponential(0.02, len(df))
        df["low"] = np.minimum(df.open, df.close) - rng.exponential(0.02, len(df))
        cs = [dict(t=int(t.timestamp()), o=o, h=h, l=l, c=c)
              for t, o, h, l, c in zip(df.time, df.open, df.high, df.low, df.close)]
        out = self._node("--features2", {"candles": cs})
        F = compute2(df)
        for k in FEATURES2:
            np.testing.assert_allclose(np.array(out["F"][k], float)[200:], F[k][200:], rtol=1e-7, atol=1e-9, err_msg=k)
        with open(os.path.join(ROOT, "research", "next_candle_model_v3.json")) as fh:
            m = json.load(fh)["model"]
        g, lm = m["members"]
        L = Logit(); L.mu, L.sd, L.w, L.b = (np.array(lm["mu"]), np.array(lm["sd"]), np.array(lm["w"]), lm["b"])
        pl = L.prob_up(np.column_stack([F[k] for k in lm["features"]]))
        for i in range(200, len(df), 7):
            p = (gbm_prob(g, {k: F[k][i] for k in FEATURES2}) + pl[i]) / 2
            self.assertAlmostEqual(out["p"][i], p, places=6)

    def test_forward_matches_lab_next_open(self):
        df = synth(4000, seed=5)
        # JS পায় শুধু শেষ 200 ক্যান্ডেল — EWM শুরুর প্রভাব নগণ্য কিনা সেটাও এখানে যাচাই হয়
        sig = binary_lab.strategies(df)["rsi_bb_rev"]
        ii, dd, rr = binary_lab.simulate(df, sig, 3, entry="next_open")
        cs = [dict(t=int(t.timestamp()), o=o, h=h, l=l, c=c)
              for t, o, h, l, c in zip(df.time, df.open, df.high, df.low, df.close)]
        js = self._node("--forward", {"expiry": 3, "candles": cs})
        lab = {int(df.time.iloc[i].timestamp()): int(r) for i, r in zip(ii, rr)}
        jsd = {int(S): int(r) for S, r in js}
        common = set(lab) & set(jsd)
        self.assertGreater(len(common), 0.97 * len(lab))           # প্রায় সব একই সিগন্যাল
        self.assertTrue(all(lab[k] == jsd[k] for k in common))     # আর একই ফল


class TestLab(unittest.TestCase):
    def test_no_overlap_and_gap_skip(self):
        df = synth(500)
        sig = np.ones(len(df)); sig[:30] = 0
        ii, dd, rr = binary_lab.simulate(df, sig, 5)
        self.assertTrue(np.all(np.diff(ii) >= 5))
        df2 = df.drop(index=range(200, 203)).reset_index(drop=True)
        ii2, _, _ = binary_lab.simulate(df2, np.r_[np.zeros(30), np.ones(len(df2) - 30)], 5)
        t = df2.time.values
        for i in ii2:   # প্রতিটা ট্রেডের এক্সপায়ারি ক্যান্ডেল বাস্তবে আছে
            self.assertIn(t[i] + np.timedelta64(5, "m"), set(t))

    def test_otc_lab_on_recorder_csv(self):
        import tempfile
        import otc_lab
        df = synth(1500, seed=9)
        df["symbol"] = "EURUSD_otc"; df["ticks"] = 5
        df["time_utc"] = df.time.dt.strftime("%Y-%m-%d %H:%M:%S")
        with tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False) as f:
            df[["time_utc", "symbol", "open", "high", "low", "close", "ticks"]].to_csv(f, index=False)
        data = otc_lab.load_recorder_csv([f.name])
        self.assertEqual(len(data["EURUSD_otc"]), 1500)
        R = otc_lab.run(data, 0.86)
        self.assertEqual(len(R), 18 * 4)
        self.assertEqual(int(R["pass"].sum()), 0)        # random walk-এ কোনো edge থাকার কথা না
        os.unlink(f.name)

    def test_holm(self):
        adj = binary_lab.holm(np.array([0.01, 0.04, 0.03]))
        np.testing.assert_allclose(adj, [0.03, 0.06, 0.06])


if __name__ == "__main__":
    unittest.main()
