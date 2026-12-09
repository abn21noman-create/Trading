"""
"পরের ক্যান্ডেল" গবেষণা v3 — অচেনা মার্কেট/ফিডে কোন মডেল টেকে? (Quotex/OTC-র আসল প্রশ্ন)

lab2-তে দেখা গেছে: একই ফিডের পরের সময়ে GBM অনেক ভালো (1% কভারেজে 57.8% বনাম 55.8%),
কিন্তু আলাদা গোল্ড ফিডে সুবিধা প্রায় নেই (55.2% বনাম 54.9%)। Quotex-এর ক্যান্ডেল আরেকটা নতুন ফিড,
তাই এখানে মাপা হয় "অচেনা মার্কেটে" নির্ভুলতা:

  A) Leave-one-market-out: ৯টা মার্কেটে শেখো → বাদ পড়া ১০ম মার্কেটে টেস্ট (১০ বার)
  B) বহু-ফিড ট্রেনিং: ১০ মার্কেট + গোল্ড ২০২১–২৩ দিয়ে শেখো → গোল্ড ২০২৪–২৫-এ টেস্ট

প্রতিযোগী: L1 (v1 logistic), L2 (v2 logistic), G2 (GBM), G2R (আরো সরল/নিয়মিত GBM,
ফিড-নির্ভর রেঞ্জ ফিচার বাদ), ENSR = (L1 + G2R)/2।
থ্রেশহোল্ড সবসময় ট্রেনিং-ডাটার ভ্যালিড অংশ থেকে (টেস্ট মার্কেট দেখে নয়)।

চালাও: python research/next_candle_lab3_robust.py   (~১০–১৫ মিনিট)
"""
import json
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, ROOT)
from binary_lab import binom_p_one_sided, breakeven  # noqa: E402
from fetch_m1 import FILES, load_gold_long, load_m1  # noqa: E402
from next_candle_lab2 import ALL, GBMModel, LogitModel, prep  # noqa: E402
from qx.features import FEATURES as V1  # noqa: E402
from qx.features2 import FEATURES2  # noqa: E402

BE86 = breakeven(0.86)
COVERS = (0.005, 0.01, 0.02, 0.05)
FEED_SENSITIVE = {"range_atr", "rng_trend", "vol_ratio", "upper_wick", "lower_wick", "wick_bal3"}
ROBUST = [f for f in FEATURES2 if f not in FEED_SENSITIVE]
T0 = time.time()


def log(*a):
    print(f"[{time.time() - T0:6.0f}s]", *a, flush=True)


def make_models():
    return {
        "L1": LogitModel(V1),
        "L2": LogitModel(FEATURES2),
        "G2": GBMModel(FEATURES2),
        "G2R": GBMModel(ROBUST, num_leaves=7, min_data_in_leaf=8000, learning_rate=0.05, lambda_l2=30.0,
                        feature_fraction=0.6),
    }


def fit_predict(Xtr, ytr, Xva, yva, tests):
    """tests: dict name → X. ফেরত: preds[model][name], cuts[model][cover] (ভ্যালিড থেকে)।"""
    rng = np.random.default_rng(0)
    sub = rng.choice(len(ytr), size=min(400_000, len(ytr)), replace=False)
    preds, cuts = {}, {}
    for k, m in make_models().items():
        if isinstance(m, LogitModel):
            m.fit(Xtr[sub], ytr[sub])
        else:
            m.fit(Xtr, ytr, Xva, yva)
        pv = m.predict(Xva)
        preds[k] = {n: m.predict(X) for n, X in tests.items()}
        preds[k]["_valid"] = pv
    preds["ENSR"] = {n: (preds["L1"][n] + preds["G2R"][n]) / 2 for n in preds["L1"]}
    for k in preds:
        conf = np.abs(preds[k]["_valid"] - 0.5)
        cuts[k] = {cv: float(np.quantile(conf, 1 - cv)) for cv in COVERS}
    return preds, cuts


def tally(p, y, cut):
    sel = np.abs(p - 0.5) >= cut
    n = int(sel.sum())
    w = int(((p[sel] > 0.5) == (y[sel] == 1)).sum())
    return n, w


def main():
    data = {}
    for name in FILES:
        X, y, t = prep(load_m1(name))
        data[name] = (X, y)
        log("prep", name, len(y))
    res = {"lomo": {}, "multifeed": {}}

    # ---------------- A) leave-one-market-out
    agg = {}
    for hold in FILES:
        trX, trY, vaX, vaY = [], [], [], []
        for name, (X, y) in data.items():
            if name == hold:
                continue
            a = int(len(y) * 0.85)
            trX.append(X[:a]); trY.append(y[:a]); vaX.append(X[a:]); vaY.append(y[a:])
        Xh, yh = data[hold]
        preds, cuts = fit_predict(np.vstack(trX), np.concatenate(trY), np.vstack(vaX), np.concatenate(vaY), {"h": Xh})
        del trX, trY, vaX, vaY
        row = {}
        for k in preds:
            row[k] = {}
            for cv in COVERS:
                n, w = tally(preds[k]["h"], yh, cuts[k][cv])
                row[k][cv] = (n, w)
                a = agg.setdefault(k, {}).setdefault(cv, [0, 0])
                a[0] += n; a[1] += w
        res["lomo"][hold] = {k: {str(cv): dict(n=n, acc=w / max(n, 1)) for cv, (n, w) in v.items()} for k, v in row.items()}
        log(f"LOMO {hold:7s}", "  ".join(f"{k} 1%:{row[k][0.01][1] / max(row[k][0.01][0], 1) * 100:5.2f}%" for k in row))
    log("== LOMO মোট (১০টা অচেনা মার্কেট একসাথে) ==")
    res["lomo_total"] = {}
    for k, d in agg.items():
        res["lomo_total"][k] = {}
        s = []
        for cv, (n, w) in d.items():
            res["lomo_total"][k][str(cv)] = dict(n=n, acc=w / n, p86=binom_p_one_sided(w, n, BE86))
            s.append(f"{cv * 100:3.2g}%:{w / n * 100:5.2f}%(n={n:,})")
        log(f"{k:5s}", "  ".join(s))
    wins = {k: sum(1 for h in FILES if res["lomo"][h][k]["0.01"]["acc"] > BE86) for k in agg}
    log("কয়টা মার্কেটে 1% কভারেজে >53.8%:", wins)
    res["lomo_wins_1pct"] = wins

    # ---------------- B) বহু-ফিড: ১০ মার্কেট + গোল্ড ২০২১–২৩ → গোল্ড ২০২৪–২৫
    Xg, yg, tg = prep(load_gold_long())
    yr = tg.astype("datetime64[Y]").astype(int) + 1970
    gtr = yr <= 2023
    trX = [X[: int(len(y) * 0.85)] for X, y in data.values()] + [Xg[gtr][: int(gtr.sum() * 0.85)]]
    trY = [y[: int(len(y) * 0.85)] for X, y in data.values()] + [yg[gtr][: int(gtr.sum() * 0.85)]]
    vaX = [X[int(len(y) * 0.85):] for X, y in data.values()] + [Xg[gtr][int(gtr.sum() * 0.85):]]
    vaY = [y[int(len(y) * 0.85):] for X, y in data.values()] + [yg[gtr][int(gtr.sum() * 0.85):]]
    del data
    te = ~gtr
    preds, cuts = fit_predict(np.vstack(trX), np.concatenate(trY), np.vstack(vaX), np.concatenate(vaY), {"g": Xg[te]})
    log("== বহু-ফিড ট্রেনিং → গোল্ড ২০২৪–২৫ ==")
    for k in preds:
        res["multifeed"][k] = {}
        s = []
        for cv in COVERS:
            n, w = tally(preds[k]["g"], yg[te], cuts[k][cv])
            res["multifeed"][k][str(cv)] = dict(n=n, acc=w / max(n, 1), p86=binom_p_one_sided(w, n, BE86))
            s.append(f"{cv * 100:3.2g}%:{w / max(n, 1) * 100:5.2f}%(n={n:,})")
        log(f"{k:5s}", "  ".join(s))
    with open(os.path.join(HERE, "next_candle_lab3_results.json"), "w") as f:
        json.dump(res, f, indent=1, default=float)
    log("done")


if __name__ == "__main__":
    main()
