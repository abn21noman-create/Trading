"""
v3.3 উন্নতির খোঁজ — শুধু ভ্যালিড ডাটায় বাছাই (গোল্ড ২০২৪–২৫ আগে দেখা, তাই শুধু রিপোর্ট)।

ট্রেন = ১০ মার্কেট + গোল্ড ২০২১–২৩ (প্রতিটার প্রথম 85%); ভ্যালিড = শেষ 15% — দুই ভাগ:
  ভ্যালিড-A (প্রথমার্ধ): early stopping + কাট-অফ; ভ্যালিড-B (দ্বিতীয়ার্ধ): স্কোর (বাছাই এখানে)

E1 বর্তমান v3.2 (GBM 600 রাউন্ড + logit গড়)   E2 GBM ২৫০০ রাউন্ড পর্যন্ত
E3 E2 + ৩১ পাতা                                 E4 E2, ওজন 0.7/0.3
E5 E2 + "দুই মডেল একমত" ফিল্টার                 E6 E2 + ৫টা নতুন ফিচার (features3)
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
import next_candle_lab2 as L2  # noqa: E402
from qx.features import FEATURES as V1, next_candle_labels  # noqa: E402
from qx.features2 import FEATURES2, WARM  # noqa: E402
from qx.features3 import FEATURES3, compute as compute3  # noqa: E402

ALL = FEATURES3
L2.ALL = ALL      # GBMModel/LogitModel কলাম খোঁজে এই তালিকায়
COVERS = (0.0025, 0.005, 0.01, 0.02)
T0 = time.time()


def log(*a):
    print(f"[{time.time() - T0:6.0f}s]", *a, flush=True)


def prep(df):
    F = compute3(df)
    y, ok = next_candle_labels(df)
    ok &= (y != 0)
    ok[:WARM] = False
    X = np.column_stack([F[k] for k in ALL]).astype(np.float32)
    return X[ok], (y[ok] > 0).astype(np.int8), df["time"].values[ok]


def score(p, y, pv_cut_src, mask=None):
    conf_src = np.abs(pv_cut_src - 0.5)
    out = {}
    for cv in COVERS:
        th = np.quantile(conf_src, 1 - cv)
        sel = np.abs(p - 0.5) >= th
        if mask is not None:
            sel &= mask
        n = int(sel.sum()); w = int(((p[sel] > 0.5) == (y[sel] == 1)).sum())
        out[cv] = (n, w / max(n, 1))
    return out


def main():
    trX, trY, vaX, vaY = [], [], [], []
    for name in FILES:
        X, y, _ = prep(load_m1(name))
        a = int(len(y) * 0.85)
        trX.append(X[:a]); trY.append(y[:a]); vaX.append(X[a:]); vaY.append(y[a:])
    Xg, yg, tg = prep(load_gold_long())
    yr = tg.astype("datetime64[Y]").astype(int) + 1970
    g = yr <= 2023
    a = int(g.sum() * 0.85)
    trX.append(Xg[g][:a]); trY.append(yg[g][:a]); vaX.append(Xg[g][a:]); vaY.append(yg[g][a:])
    Xte, yte = Xg[~g], yg[~g]
    del Xg
    # ভ্যালিড-A/B: প্রতিটা মার্কেটের ভ্যালিড অংশ সময় অনুযায়ী দুই ভাগ
    vA = [x[: len(x) // 2] for x in vaX]; vB = [x[len(x) // 2:] for x in vaX]
    yA = [x[: len(x) // 2] for x in vaY]; yB = [x[len(x) // 2:] for x in vaY]
    Xtr, ytr = np.vstack(trX), np.concatenate(trY)
    XA, yA, XB, yB = np.vstack(vA), np.concatenate(yA), np.vstack(vB), np.concatenate(yB)
    del trX, trY, vaX, vaY
    log("train", len(ytr), "valA", len(yA), "valB", len(yB), "test", len(yte))

    sub = np.random.default_rng(0).choice(len(ytr), size=500_000, replace=False)
    lg = L2.LogitModel(V1).fit(Xtr[sub], ytr[sub])
    pl = {k: lg.predict(X) for k, X in (("A", XA), ("B", XB), ("T", Xte))}
    gbms = {
        "G600": L2.GBMModel(FEATURES2),
        "G2500": L2.GBMModel(FEATURES2, rounds=2500),
        "G2500L31": L2.GBMModel(FEATURES2, rounds=2500, num_leaves=31, min_data_in_leaf=2000),
        "G3_2500": L2.GBMModel(FEATURES3, rounds=2500),
    }
    pg = {}
    for k, m in gbms.items():
        log("fit", k)
        m.fit(Xtr, ytr, XA, yA)
        pg[k] = {s: m.predict(X) for s, X in (("A", XA), ("B", XB), ("T", Xte))}
    exps = {
        "E1 v3.2": ("G600", 0.5, False),
        "E2 2500r": ("G2500", 0.5, False),
        "E3 31leaf": ("G2500L31", 0.5, False),
        "E4 w.7": ("G2500", 0.7, False),
        "E5 agree": ("G2500", 0.5, True),
        "E6 feat3": ("G3_2500", 0.5, False),
        "E7 feat3 w.7": ("G3_2500", 0.7, False),
    }
    res = {}
    for name, (gk, w, agree) in exps.items():
        P = {s: w * pg[gk][s] + (1 - w) * pl[s] for s in ("A", "B", "T")}
        mB = ((pg[gk]["B"] > 0.5) == (pl["B"] > 0.5)) if agree else None
        mT = ((pg[gk]["T"] > 0.5) == (pl["T"] > 0.5)) if agree else None
        sB, sT = score(P["B"], yB, P["A"], mB), score(P["T"], yte, P["A"], mT)
        res[name] = dict(valB={str(k): v for k, v in sB.items()}, gold2425={str(k): v for k, v in sT.items()},
                         best_iter=gbms[gk].b.best_iteration)
        log(f"{name:12s} valB " + " ".join(f"{cv * 100:4.2g}%:{a * 100:5.2f}%({n})" for cv, (n, a) in sB.items())
            + " | gold " + " ".join(f"{cv * 100:4.2g}%:{a * 100:5.2f}%({n})" for cv, (n, a) in sT.items()))
    with open(os.path.join(HERE, "next_candle_lab4_results.json"), "w") as f:
        json.dump(res, f, indent=1)
    log("done")


if __name__ == "__main__":
    main()
