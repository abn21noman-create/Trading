"""
extension-এর চূড়ান্ত "পরের ক্যান্ডেল" মডেল (v3) — lab2/lab3-এর ফল দেখে বাছাই করা ডিজাইন।

  ট্রেনিং: ১০ মার্কেট (২০২৩) + গোল্ড ২০২১–২৩, প্রতিটার প্রথম 85% → ভ্যালিড শেষ 15% (early stopping + লেভেল)
  সৎ টেস্ট: গোল্ড ২০২৪–২৫ (ট্রেনিং-এ নেই) — যে মডেল extension-এ যায় ঠিক সেটারই ফল
  মডেল: ENS = LightGBM (v2 ফিচার) আর logistic (v1 ফিচার)-এর গড়

লেভেল (ভ্যালিড ডাটার আত্মবিশ্বাসের quantile): c5 = সেরা 5%, c2 = 2%, c1 = 1%, c05 = 0.5% ক্যান্ডেল

চালাও: python research/next_candle_train_final.py   (~৩–৪ মিনিট)
লেখে: research/next_candle_model_v3.json (মডেল + টেস্ট ফল + self-test), extension/model.js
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
from qx.gbm_export import compact, prob as gbm_prob  # noqa: E402

LEVELS = {"c5": 0.05, "c2": 0.02, "c1": 0.01, "c05": 0.005}
T0 = time.time()


def log(*a):
    print(f"[{time.time() - T0:6.0f}s]", *a, flush=True)


def main():
    trX, trY, vaX, vaY = [], [], [], []
    for name in FILES:
        X, y, _ = prep(load_m1(name))
        a = int(len(y) * 0.85)
        trX.append(X[:a]); trY.append(y[:a]); vaX.append(X[a:]); vaY.append(y[a:])
    Xg, yg, tg = prep(load_gold_long())
    yr = tg.astype("datetime64[Y]").astype(int) + 1970
    gtr = yr <= 2023
    Xgt, ygt = Xg[gtr], yg[gtr]
    a = int(len(ygt) * 0.85)
    trX.append(Xgt[:a]); trY.append(ygt[:a]); vaX.append(Xgt[a:]); vaY.append(ygt[a:])
    Xte, yte, tte = Xg[~gtr], yg[~gtr], tg[~gtr]
    del Xg, Xgt
    Xtr, ytr, Xva, yva = np.vstack(trX), np.concatenate(trY), np.vstack(vaX), np.concatenate(vaY)
    del trX, trY, vaX, vaY
    log("train", len(ytr), "valid", len(yva), "test(gold 2024-25)", len(yte))

    g = GBMModel(FEATURES2).fit(Xtr, ytr, Xva, yva)
    sub = np.random.default_rng(0).choice(len(ytr), size=min(500_000, len(ytr)), replace=False)
    lg = LogitModel(V1).fit(Xtr[sub], ytr[sub])
    del Xtr

    gm = compact(g.b, FEATURES2, num_iteration=g.b.best_iteration)
    lm = dict(kind="logit", v=1, features=V1, mu=lg.m.mu.tolist(), sd=lg.m.sd.tolist(), w=lg.m.w.tolist(), b=float(lg.m.b))

    def ens(X):
        return (g.predict(X) + lg.predict(X)) / 2

    pv = ens(Xva)
    conf = np.abs(pv - 0.5)
    levels = {k: float(np.quantile(conf, 1 - cv)) for k, cv in LEVELS.items()}
    log("levels", levels)

    pt = ens(Xte)
    ct = np.abs(pt - 0.5)
    test = {}
    for k, th in levels.items():
        sel = ct >= th
        n = int(sel.sum()); w = int(((pt[sel] > 0.5) == (yte[sel] == 1)).sum())
        test[k] = dict(n=n, cover=n / len(yte), acc=w / n, p86=binom_p_one_sided(w, n, breakeven(0.86)),
                       p92=binom_p_one_sided(w, n, breakeven(0.92)))
        calls = sel & (pt > 0.5)
        test[k]["call_acc"] = float((yte[calls] == 1).mean()) if calls.any() else None
        test[k]["put_acc"] = float((yte[sel & (pt < 0.5)] == 0).mean()) if (sel & (pt < 0.5)).any() else None
        log(f"gold 2024-25 {k}: n={n:,} cover={n / len(yte):.2%} acc={w / n:.2%} p86={test[k]['p86']:.2g} "
            f"CALL {test[k]['call_acc']:.2%} PUT {test[k]['put_acc']:.2%}")
    test["all"] = dict(n=len(yte), acc=float(((pt > 0.5) == (yte == 1)).mean()))
    by_year = {}
    yrs = tte.astype("datetime64[Y]").astype(int) + 1970
    for y_ in sorted(set(yrs)):
        m = (yrs == y_) & (ct >= levels["c1"])
        by_year[int(y_)] = dict(n=int(m.sum()), acc=float(((pt[m] > 0.5) == (yte[m] == 1)).mean()))
    log("by year c1:", by_year)

    # self-test: কয়েকটা সারিতে LightGBM-এর নিজের সম্ভাবনা (lightgbm ছাড়াই টেস্ট করা যাবে)
    rng = np.random.default_rng(1)
    rows = rng.choice(len(yva), 25, replace=False)
    gi = [ALL.index(k) for k in FEATURES2]
    selftest = []
    for r in rows:
        x = Xva[r, gi].astype(float)
        p_lgb = float(g.b.predict(x.reshape(1, -1), num_iteration=g.b.best_iteration)[0])
        assert abs(gbm_prob(gm, list(x)) - p_lgb) < 1e-9
        selftest.append(dict(x=x.tolist(), p=p_lgb))

    model = dict(kind="ens", v=2, members=[gm, lm], levels=levels,
                 note="ENS(LightGBM v2 + logistic v1); trained 10 mkts 2023 + gold 2021-23; honest test gold 2024-25")
    out = dict(model=model, test_gold_2024_25=test, by_year=by_year, selftest=selftest,
               best_iteration=int(g.b.best_iteration))
    with open(os.path.join(HERE, "next_candle_model_v3.json"), "w") as f:
        json.dump(out, f, separators=(",", ":"))
    with open(os.path.join(ROOT, "extension", "model.js"), "w") as f:
        f.write("// স্বয়ংক্রিয়ভাবে তৈরি: python research/next_candle_train_final.py — হাতে বদলাবে না\n")
        f.write("(typeof window !== 'undefined' ? window : globalThis).QXModel = "
                + json.dumps(model, separators=(",", ":")) + ";\n")
    log("লেখা হলো: next_candle_model_v3.json + extension/model.js", os.path.getsize(os.path.join(ROOT, "extension", "model.js")))


if __name__ == "__main__":
    main()
