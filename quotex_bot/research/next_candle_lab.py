"""
"পরের ক্যান্ডেল" (১ মিনিট) prediction গবেষণা — প্যাটার্ন + ইন্ডিকেটর + মেশিন লার্নিং, সৎ পরিসংখ্যান।

প্রশ্ন: ক্যান্ডেল প্যাটার্ন আর নানা ইন্ডিকেটর একসাথে হিসাব করে কি পরের ক্যান্ডেলের রঙ
break-even (payout 0.86 → 53.8%, 0.92 → 52.1%)-এর বেশি বার ঠিক বলা যায়?

  A) প্রতিটা প্যাটার্ন একা (পাঠ্যবইয়ের দিক) — ১০ মার্কেট (২০২৩) OOS + গোল্ড ২০২১–২৫, Holm
  B) সব ২৪টা ফিচার একসাথে logistic regression:
     ট্রেনিং = ১০ মার্কেটের প্রথম 60% সময়; টেস্ট = বাকি 40% + সম্পূর্ণ আলাদা গোল্ড ফিড ২০২১–২৫
     আত্মবিশ্বাস (|p−0.5|) যত বেশি, তত কম ট্রেড — প্রতিটা স্তরে নির্ভুলতা দেখানো হয়
  এন্ট্রি = পরের ক্যান্ডেলের open, ফল = সেই ক্যান্ডেলের close (সমান হলে বাদ)।

চালাও: python research/next_candle_lab.py     (~২–৩ মিনিট)
ফল: research/next_candle_model.json (extension-এ বসানো ওজন), কনসোলে টেবিল
"""
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, ROOT)
from binary_lab import binom_p_one_sided, breakeven, holm  # noqa: E402
from fetch_m1 import FILES, load_gold_long, load_m1  # noqa: E402
from qx.features import FEATURES, PATTERNS, Logit, compute, next_candle_labels  # noqa: E402

BE86, BE92 = breakeven(0.86), breakeven(0.92)


def prep(df):
    F = compute(df)
    y, ok = next_candle_labels(df)
    ok &= (y != 0)
    ok[:50] = False
    X = np.column_stack([F[k] for k in FEATURES])
    return F, X, y, ok


def pattern_table(sets, label):
    """sets: list of (F, y, mask)। প্রতিটা প্যাটার্ন: পাঠ্যবইয়ের দিকে ট্রেড করলে জয়ের হার।"""
    rows = []
    for p in PATTERNS:
        w = n = 0
        for F, y, m in sets:
            s = F[p]
            sel = m & (s != 0)
            n += int(sel.sum())
            w += int((np.sign(s[sel]) == y[sel]).sum())
        rows.append((p, n, w))
    pv = np.array([min(binom_p_one_sided(w, n, 0.5), binom_p_one_sided(n - w, n, 0.5)) * 2 for _, n, w in rows])
    adj = holm(np.minimum(pv, 1))
    print(f"\n== A) প্যাটার্ন একা — {label} (পাঠ্যবইয়ের দিক; ৫০%-এর নিচে মানে উল্টো হয়) ==")
    print(f"{'প্যাটার্ন':24s} {'n':>9s} {'জয়%':>7s} {'Holm p (≠50%)':>14s}  >53.8%?")
    out = []
    for (p, n, w), a in zip(rows, adj):
        wr = w / n if n else float("nan")
        print(f"{p:24s} {n:9,d} {wr:7.2%} {a:14.2g}  {'হ্যাঁ' if wr > BE86 and a < .05 else 'না'}")
        out.append(dict(pattern=p, n=n, wr=wr, p_holm=float(a)))
    return out


def conf_table(p_up, y, label):
    print(f"\n== B) logistic মডেল — {label} ==")
    print(f"{'|p−0.5| ≥':>10s} {'ট্রেড':>9s} {'কভারেজ':>8s} {'নির্ভুলতা':>9s} {'p vs 52.1%':>11s} {'p vs 53.8%':>11s}")
    out = []
    for th in (0.0, 0.02, 0.04, 0.06, 0.08, 0.10):
        sel = np.abs(p_up - 0.5) >= th
        n = int(sel.sum())
        if n == 0:
            continue
        w = int((np.where(p_up[sel] > 0.5, 1, -1) == y[sel]).sum())
        a, b = binom_p_one_sided(w, n, BE92), binom_p_one_sided(w, n, BE86)
        print(f"{th:10.2f} {n:9,d} {n / len(y):8.2%} {w / n:9.2%} {a:11.2g} {b:11.2g}")
        out.append(dict(th=th, n=n, acc=w / n, p92=a, p86=b))
    return out


def main():
    rng = np.random.default_rng(0)
    is_X, is_y = [], []
    oos_sets, oos_pack = [], []
    for name in FILES:
        df = load_m1(name)
        F, X, y, ok = prep(df)
        cut = int(len(df) * 0.6)
        ism = ok.copy(); ism[cut:] = False
        osm = ok.copy(); osm[:cut] = False
        idx = np.flatnonzero(ism)
        idx = rng.choice(idx, size=min(40_000, len(idx)), replace=False)
        is_X.append(X[idx]); is_y.append(y[idx])
        oos_sets.append((F, y, osm))
        oos_pack.append((name, X[osm], y[osm]))
        print("prep", name, flush=True)
    A1 = pattern_table(oos_sets, "১০ মার্কেট ২০২৩ OOS")

    g = load_gold_long()
    Fg, Xg, yg, okg = prep(g)
    A2 = pattern_table([(Fg, yg, okg)], "গোল্ড ২০২১–২৫ (আলাদা ফিড)")

    X = np.vstack(is_X); y = np.concatenate(is_y)
    model = Logit(l2=5.0, iters=400, lr=0.5).fit(X, (y > 0).astype(float))
    Xo = np.vstack([p[1] for p in oos_pack]); yo = np.concatenate([p[2] for p in oos_pack])
    B1 = conf_table(model.prob_up(Xo), yo, "১০ মার্কেট ২০২৩ OOS")
    B2 = conf_table(model.prob_up(Xg[okg]), yg[okg], "গোল্ড ২০২১–২৫ (মডেল কখনো দেখেনি)")

    print("\nমডেলের সবচেয়ে ভারী ফিচার (standardized ওজন, + মানে উপরে যাওয়ার দিকে):")
    for i in np.argsort(-np.abs(model.w))[:8]:
        print(f"  {FEATURES[i]:22s} {model.w[i]:+.3f}")

    exp = model.export()
    exp["research"] = dict(
        trained_on="10 markets 2023 M1, first 60% (400k rows)",
        oos_10mkt=B1, gold_2021_25=B2, patterns_10mkt=A1, patterns_gold=A2)
    with open(os.path.join(HERE, "next_candle_model.json"), "w") as f:
        json.dump(exp, f, indent=1, ensure_ascii=False)
    # extension-এর জন্য (গবেষণার সারাংশ ছাড়া শুধু ওজন)
    js = {k: exp[k] for k in ("features", "mu", "sd", "w", "b")}
    js["threshold"] = 0.04
    js["research_note"] = "trained on 10 markets 2023 M1 (first 60%); gold 2021-25 unseen: |p-0.5|>=0.04 → 54.5%"
    with open(os.path.join(ROOT, "extension", "model.js"), "w") as f:
        f.write("// স্বয়ংক্রিয়ভাবে তৈরি: python research/next_candle_lab.py — হাতে বদলাবে না\n")
        f.write("(typeof window !== 'undefined' ? window : globalThis).QXModel = " + json.dumps(js) + ";\n")
    print("\nমডেল লেখা হলো: research/next_candle_model.json + extension/model.js")


if __name__ == "__main__":
    main()
