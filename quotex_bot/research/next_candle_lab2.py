"""
"পরের ক্যান্ডেল" গভীর গবেষণা v2 — কোন মডেল/ফিচার সত্যিই ভালো, সৎভাবে বাছাই।

ডিজাইন (বাছাইয়ের পক্ষপাত এড়াতে তিন ভাগ):
  ট্রেন  = ১০ মার্কেটের (২০২৩) প্রথম 60% সময়
  ভ্যালিড = 60–80%   → এখানেই মডেল/থ্রেশহোল্ড বাছাই হয়
  টেস্ট  = শেষ 20% + সম্পূর্ণ আলাদা গোল্ড ফিড ২০২১–২৫ (একবারই দেখা হয়, বাছাইয়ে ব্যবহার হয় না)

প্রতিযোগী:
  L1  logistic, v1 ফিচার (২৪টা; extension v2-এ যা ছিল)
  L2  logistic, v2 ফিচার (৩৮টা)
  G2  LightGBM (gradient boosted trees), v2 ফিচার — non-linear interaction ধরে
  G2T LightGBM, v2 + দিনের সময় (OTC ২৪/৭ বলে extension-এ নেওয়া হবে না, শুধু জানার জন্য)
  ENS L2 আর G2-র গড়

তুলনা "সমান কভারেজে": প্রতিটা মডেলের সবচেয়ে আত্মবিশ্বাসী 0.25% / 0.5% / 1% / 2% / 5% ক্যান্ডেল
(কাট-অফ ভ্যালিড সেট থেকে, তারপর টেস্টে প্রয়োগ)।

চালাও: python research/next_candle_lab2.py      (~৫–১০ মিনিট, ~২.৫GB RAM)
ফল:   research/next_candle_lab2_results.json, research/next_candle_model_v2.json (বিজয়ী)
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
from qx.features import FEATURES as V1, next_candle_labels  # noqa: E402
from qx.features2 import FEATURES2, TIME, WARM, compute  # noqa: E402

BE86, BE92 = breakeven(0.86), breakeven(0.92)
COVERS = (0.0025, 0.005, 0.01, 0.02, 0.05)
ALL = FEATURES2 + TIME
T0 = time.time()


def log(*a):
    print(f"[{time.time() - T0:6.0f}s]", *a, flush=True)


def prep(df):
    F = compute(df, with_time=True)
    y, ok = next_candle_labels(df)
    ok &= (y != 0)
    ok[:WARM] = False
    X = np.column_stack([F[k] for k in ALL]).astype(np.float32)
    return X[ok], (y[ok] > 0).astype(np.int8), df["time"].values[ok]


def cols(names):
    return [ALL.index(k) for k in names]


class LogitModel:
    def __init__(self, names):
        self.names, self.idx = names, cols(names)

    def fit(self, X, y, Xv=None, yv=None):
        from qx.features import Logit
        self.m = Logit(l2=5.0, iters=500, lr=0.5).fit(X[:, self.idx].astype(float), y.astype(float))
        return self

    def predict(self, X):
        return self.m.prob_up(X[:, self.idx].astype(float))


class GBMModel:
    def __init__(self, names, **kw):
        self.names, self.idx, self.kw = names, cols(names), kw

    def fit(self, X, y, Xv, yv):
        import lightgbm as lgb
        params = dict(objective="binary", learning_rate=0.03, num_leaves=15, min_data_in_leaf=3000,
                      feature_fraction=0.7, bagging_fraction=0.7, bagging_freq=1, lambda_l2=10.0,
                      max_bin=63, verbose=-1, num_threads=2, seed=1)
        kw = dict(self.kw)
        rounds = kw.pop("rounds", 600)
        params.update(kw)
        dtr = lgb.Dataset(X[:, self.idx], y, free_raw_data=True)
        dva = lgb.Dataset(Xv[:, self.idx], yv, reference=dtr)
        self.b = lgb.train(params, dtr, num_boost_round=rounds, valid_sets=[dva],
                           callbacks=[lgb.early_stopping(60, verbose=False)])
        log("  GBM best_iter", self.b.best_iteration)
        return self

    def predict(self, X):
        return self.b.predict(X[:, self.idx], num_iteration=self.b.best_iteration)


def cutoffs(p_valid):
    conf = np.abs(p_valid - 0.5)
    return {cv: float(np.quantile(conf, 1 - cv)) for cv in COVERS}


def score(p, y, cuts):
    conf = np.abs(p - 0.5)
    out = {}
    for cv, th in cuts.items():
        sel = conf >= th
        n = int(sel.sum())
        w = int(((p[sel] > 0.5) == (y[sel] == 1)).sum())
        out[cv] = dict(th=th, n=n, cover=n / len(y), acc=w / n if n else float("nan"),
                       p86=binom_p_one_sided(w, n, BE86) if n else 1.0,
                       p92=binom_p_one_sided(w, n, BE92) if n else 1.0)
    # সব ক্যান্ডেলে নির্ভুলতা
    out["all"] = dict(acc=float(((p > 0.5) == (y == 1)).mean()), n=len(y))
    return out


def show(name, res):
    s = "  ".join(f"{cv * 100:4.2g}%:{res[cv]['acc'] * 100:5.2f}%(n={res[cv]['n']:,})" for cv in COVERS)
    log(f"{name:5s} all {res['all']['acc'] * 100:5.2f}%  {s}")


def main():
    tr, va, te = ([], [], []), ([], [], []), ([], [], [])
    per_sym_test = {}
    for name in FILES:
        X, y, t = prep(load_m1(name))
        n = len(y)
        a, b = int(n * 0.6), int(n * 0.8)
        for pack, sl in ((tr, slice(0, a)), (va, slice(a, b)), (te, slice(b, n))):
            pack[0].append(X[sl]); pack[1].append(y[sl]); pack[2].append(np.full(sl.stop - sl.start, name, dtype=object))
        log("prep", name, n)
    Xtr, ytr = np.vstack(tr[0]), np.concatenate(tr[1])
    Xva, yva, sva = np.vstack(va[0]), np.concatenate(va[1]), np.concatenate(va[2])
    Xte, yte, ste = np.vstack(te[0]), np.concatenate(te[1]), np.concatenate(te[2])
    del tr, va, te
    log("train", len(ytr), "valid", len(yva), "test", len(yte))

    models = {
        "L1": LogitModel(V1),
        "L2": LogitModel(FEATURES2),
        "G2": GBMModel(FEATURES2),
        "G2T": GBMModel(FEATURES2 + TIME),
    }
    rng = np.random.default_rng(0)
    sub = rng.choice(len(ytr), size=min(500_000, len(ytr)), replace=False)  # logistic-এর জন্য যথেষ্ট
    preds_va, preds_te = {}, {}
    for k, m in models.items():
        log("fit", k)
        if isinstance(m, LogitModel):
            m.fit(Xtr[sub], ytr[sub])
        else:
            m.fit(Xtr, ytr, Xva, yva)
        preds_va[k], preds_te[k] = m.predict(Xva), m.predict(Xte)
    preds_va["ENS"] = (preds_va["L2"] + preds_va["G2"]) / 2
    preds_te["ENS"] = (preds_te["L2"] + preds_te["G2"]) / 2

    results = {"valid": {}, "test": {}, "gold": {}, "per_symbol_test": {}, "gold_years": {}}
    cuts = {}
    log("== ভ্যালিড (বাছাই এখানে) ==")
    for k in preds_va:
        cuts[k] = cutoffs(preds_va[k])
        results["valid"][k] = score(preds_va[k], yva, cuts[k]); show(k, results["valid"][k])

    # বিজয়ী: ভ্যালিডে 0.5%, 1%, 2% কভারেজে গড় নির্ভুলতা সবচেয়ে বেশি (G2T বাদ — extension-এ সময় নেই)
    cand = [k for k in preds_va if k != "G2T"]
    best = max(cand, key=lambda k: np.mean([results["valid"][k][cv]["acc"] for cv in (0.005, 0.01, 0.02)]))
    log("ভ্যালিডে বিজয়ী:", best)

    log("== টেস্ট: ১০ মার্কেট শেষ 20% ==")
    for k in preds_te:
        results["test"][k] = score(preds_te[k], yte, cuts[k]); show(k, results["test"][k])
    for sym in FILES:
        m = ste == sym
        results["per_symbol_test"][sym] = {k: score(preds_te[k][m], yte[m], cuts[k]) for k in ("L1", best)}
    del Xtr, Xva, Xte

    log("== টেস্ট: গোল্ড ২০২১–২৫ (কখনো দেখেনি) ==")
    Xg, yg, tg = prep(load_gold_long())
    pg = {k: m.predict(Xg) for k, m in models.items()}
    pg["ENS"] = (pg["L2"] + pg["G2"]) / 2
    for k in pg:
        results["gold"][k] = score(pg[k], yg, cuts[k]); show(k, results["gold"][k])
    yrs = tg.astype("datetime64[Y]").astype(int) + 1970
    for yr in sorted(set(yrs)):
        m = yrs == yr
        results["gold_years"][int(yr)] = {k: score(pg[k][m], yg[m], cuts[k]) for k in ("L1", best)}
        log(yr, " ".join(f"{k} 1%:{results['gold_years'][int(yr)][k][0.01]['acc'] * 100:.2f}%"
                         f"/2%:{results['gold_years'][int(yr)][k][0.02]['acc'] * 100:.2f}%" for k in ("L1", best)))

    # CALL বনাম PUT
    for k in ("L1", best):
        conf = np.abs(pg[k] - 0.5)
        sel = conf >= cuts[k][0.01]
        for d, nm in ((1, "CALL"), (0, "PUT")):
            s = sel & ((pg[k] > 0.5) == (d == 1))
            log(f"gold {k} 1% {nm}: n={int(s.sum()):,} acc={((yg[s] == d).mean()) * 100:.2f}%")

    results["best"] = best
    results["cuts"] = {k: {str(cv): v for cv, v in c.items()} for k, c in cuts.items()}
    with open(os.path.join(HERE, "next_candle_lab2_results.json"), "w") as f:
        json.dump(json.loads(json.dumps(results, default=float).replace("NaN", "null")), f, indent=1)

    # বিজয়ী মডেল export (GBM হলে গাছগুলো JSON-এ)
    exp = {"kind": best, "features": models["L2"].names, "cuts": results["cuts"][best]}
    if best in ("G2", "ENS"):
        exp["gbm"] = models["G2"].b.dump_model(num_iteration=models["G2"].b.best_iteration)
    if best in ("L2", "ENS"):
        lm = models["L2"].m
        exp["logit"] = dict(mu=lm.mu.tolist(), sd=lm.sd.tolist(), w=lm.w.tolist(), b=float(lm.b))
    if best == "L1":
        lm = models["L1"].m
        exp["features"] = V1
        exp["logit"] = dict(mu=lm.mu.tolist(), sd=lm.sd.tolist(), w=lm.w.tolist(), b=float(lm.b))
    with open(os.path.join(HERE, "next_candle_model_v2.json"), "w") as f:
        json.dump(exp, f)
    if "gbm" in exp:
        imp = models["G2"].b.feature_importance("gain")
        log("GBM সবচেয়ে কাজের ফিচার:", ", ".join(f"{models['G2'].names[i]}" for i in np.argsort(-imp)[:12]))
    log("done")


if __name__ == "__main__":
    main()
