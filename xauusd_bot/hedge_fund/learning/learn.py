"""
🎓 Learn — shadow trade-এর ফল থেকে পরিসংখ্যান দিয়ে "শেখা"
==========================================================
    python learning/learn.py                 রিপোর্ট দেখাও (কিছু বদলায় না)
    python learning/learn.py --apply         পাস করা variant promote করো
    python learning/learn.py --backfill      ঐতিহাসিক CSV দিয়ে pipeline test

"শেখা" মানে এখানে: কোন (symbol, strategy variant) জোড়া খরচ বাদেও ধারাবাহিকভাবে
লাভ দিচ্ছে তা **forward data** দিয়ে মাপা, এবং ভাগ্য বাদ দিতে কঠোর পরীক্ষা:
  1. ন্যূনতম ৫০টা trade ও ৩০ দিনের forward data (অল্প data = noise)
  2. গড় R > 0 এবং Profit Factor ≥ 1.1 (খরচ বাদে)
  3. t-stat ≥ Bonferroni সীমা — ১২০টা জোড়া একসাথে পরীক্ষা করলে কয়েকটা
     ভাগ্যক্রমে ভালো দেখাবেই; সীমা N অনুযায়ী উঁচু হয় (N=120 => t ≈ 3.3)
  4. প্রথম অর্ধেক ও শেষ অর্ধেক — দুটোতেই লাভ (স্থায়িত্ব)
পাস করলে strategy_config.json-এ লেখে; bot পরদিন থেকে সেই symbol/variant-এ
demo order দেয়। পরে খারাপ হলে (শেষ ৫০ trade-এ গড় R < 0) নিজে থেকে বাদ দেয়।

v2 আপগ্রেড (power analysis-এর ফল: একক জোড়ায় 0.2R edge প্রমাণে ~৫৪ মাস লাগে,
কিন্তু একটা variant-কে সব symbol একসাথে মিলিয়ে পরীক্ষা করলে ~৪ মাস):
  - "pooled" পরীক্ষা: প্রতিটা variant-এর সব symbol-এর trade একসাথে (১০ গুণ বেশি data)
    + breadth শর্ত: ≥ ৬০% symbol-এ গড় লাভ, এবং সেরা ২টা symbol বাদ দিলেও গড় > 0
      (এক-দুটো market-এর ভাগ্যে promote নয়)
  - Holm step-down সংশোধন (Bonferroni-র চেয়ে শক্তিশালী, একই ৫% ভুল-সীমা)
  - pooled পাস করলে সেই variant সব symbol-এর "default" হয়
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
from datetime import datetime, timezone

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

from strategy.trend import PARAM_GRID, StrategyParams  # noqa: E402
from backtest.v2 import _norm_ppf  # noqa: E402
from learning.shadow import TRADES_CSV  # noqa: E402

STRATEGY_FILE = os.path.join(ROOT, "strategy_config.json")
BACKFILL_CSV = os.path.join(HERE, "backfill_trades.csv")


def load_trades(path=TRADES_CSV, include_backfill=False) -> pd.DataFrame:
    if not os.path.exists(path):
        return pd.DataFrame()
    df = pd.read_csv(path)
    if not include_backfill and "source" in df:
        df = df[df["source"] == "forward"]
    if df.empty:
        return df
    df["exit_time"] = pd.to_datetime(df["exit_time"], utc=True)
    return df.sort_values("exit_time").reset_index(drop=True)


def evaluate(trades: pd.DataFrame, min_trades=50, min_days=30, alpha=0.05,
             min_pf=1.1, n_tested: int | None = None) -> tuple[pd.DataFrame, float]:
    """প্রতি (symbol, config)-এর পরিসংখ্যান + পাস/ফেল। return: (table, t_crit)।"""
    if trades.empty:
        return pd.DataFrame(), float("nan")
    rows = []
    for (sym, cfg), g in trades.groupby(["symbol", "config"]):
        r = g["r_net"].to_numpy(float)
        n = len(r)
        sd = r.std(ddof=1) if n > 1 else 0.0
        t = r.mean() / sd * math.sqrt(n) if sd > 0 else 0.0
        gains, losses = r[r > 0].sum(), -r[r < 0].sum()
        half = n // 2
        days = (g["exit_time"].max() - g["exit_time"].min()).total_seconds() / 86400
        rows.append({"symbol": sym, "config": cfg, "n": n, "mean_R": r.mean(),
                     "total_R": r.sum(), "win": float((r > 0).mean()),
                     "pf": gains / losses if losses > 0 else (np.inf if gains > 0 else 0.0),
                     "t": t, "days": days,
                     "h1": r[:half].mean() if half else 0.0,
                     "h2": r[half:].mean() if n - half else 0.0,
                     "last50": r[-50:].mean()})
    tab = pd.DataFrame(rows)
    # Bonferroni: মোট যতগুলো জোড়া নজরে রাখা হচ্ছে (কম trade-ওয়ালাগুলোসহ)
    N = max(n_tested or 0, len(tab), 1)
    t_crit = _norm_ppf(1 - alpha / N)
    tab["pass"] = ((tab["n"] >= min_trades) & (tab["days"] >= min_days) &
                   (tab["mean_R"] > 0) & (tab["pf"] >= min_pf) & (tab["t"] >= t_crit) &
                   (tab["h1"] > 0) & (tab["h2"] > 0))
    return tab.sort_values("t", ascending=False).reset_index(drop=True), t_crit


def _stats_row(r: np.ndarray, times: pd.Series) -> dict:
    n = len(r)
    sd = r.std(ddof=1) if n > 1 else 0.0
    t = r.mean() / sd * math.sqrt(n) if sd > 0 else 0.0
    gains, losses = r[r > 0].sum(), -r[r < 0].sum()
    half = n // 2
    return {"n": n, "mean_R": r.mean() if n else 0.0, "total_R": r.sum(),
            "win": float((r > 0).mean()) if n else 0.0,
            "pf": gains / losses if losses > 0 else (np.inf if gains > 0 else 0.0),
            "t": t, "days": (times.max() - times.min()).total_seconds() / 86400 if n else 0.0,
            "h1": r[:half].mean() if half else 0.0, "h2": r[half:].mean() if n - half else 0.0,
            "last50": r[-50:].mean() if n else 0.0, "last100": r[-100:].mean() if n else 0.0}


def holm_reject(pvals: np.ndarray, alpha: float = 0.05) -> np.ndarray:
    """Holm (1979) step-down: family-wise ভুল ≤ alpha, Bonferroni-র চেয়ে বেশি শক্তি।"""
    m = len(pvals)
    order = np.argsort(pvals)
    rej = np.zeros(m, dtype=bool)
    for k, idx in enumerate(order):
        if pvals[idx] <= alpha / (m - k):
            rej[idx] = True
        else:
            break
    return rej


def evaluate_v2(trades: pd.DataFrame, min_trades=50, min_days=30, alpha=0.05, min_pf=1.1,
                n_symbols: int | None = None, min_breadth=0.6,
                pooled_min_trades=150) -> tuple[pd.DataFrame, pd.DataFrame]:
    """
    pair (symbol×variant) + pooled (variant, সব symbol) — দুই স্তর একই Holm family-তে।
    return: (pair_table, pooled_table)
    """
    from backtest.v2 import _norm_cdf
    if trades.empty:
        return pd.DataFrame(), pd.DataFrame()
    pair_rows = []
    for (sym, cfg), g in trades.groupby(["symbol", "config"]):
        pair_rows.append({"symbol": sym, "config": cfg,
                          **_stats_row(g["r_net"].to_numpy(float), g["exit_time"])})
    pairs = pd.DataFrame(pair_rows)
    pool_rows = []
    for cfg, g in trades.groupby("config"):
        g = g.sort_values("exit_time")
        per_sym = g.groupby("symbol")["r_net"].agg(["count", "mean"])
        elig = per_sym[per_sym["count"] >= 10]
        breadth = float((elig["mean"] > 0).mean()) if len(elig) else 0.0
        # সেরা ২টা symbol বাদ দিলেও কি লাভ থাকে? (এক-দুটো market-এর ভাগ্য ধরা)
        top2 = per_sym.sort_values("mean", ascending=False).index[:2]
        rest = g[~g["symbol"].isin(top2)]["r_net"]
        ex_top2 = float(rest.mean()) if len(rest) else 0.0
        pool_rows.append({"config": cfg, "symbols": int(len(per_sym)), "breadth": breadth,
                          "ex_top2": ex_top2,
                          **_stats_row(g["r_net"].to_numpy(float), g["exit_time"])})
    pooled = pd.DataFrame(pool_rows)
    # family: সম্ভাব্য সব জোড়া + সব variant (দেখা না গেলেও গোনা হয় — রক্ষণশীল)
    n_pairs_family = max(len(pairs), len(PARAM_GRID) * (n_symbols or 0))
    p_pairs = 1 - pairs["t"].apply(_norm_cdf).to_numpy()
    p_pool = 1 - pooled["t"].apply(_norm_cdf).to_numpy()
    extra = n_pairs_family - len(pairs)          # না-দেখা জোড়া = p=1
    allp = np.concatenate([p_pairs, p_pool, np.ones(max(0, extra))])
    rej = holm_reject(allp, alpha)
    pairs["holm"] = rej[:len(pairs)]
    pooled["holm"] = rej[len(pairs):len(pairs) + len(pooled)]
    base = lambda d, mt: ((d["n"] >= mt) & (d["days"] >= min_days) & (d["mean_R"] > 0) &
                          (d["pf"] >= min_pf) & (d["h1"] > 0) & (d["h2"] > 0) & d["holm"])
    pairs["pass"] = base(pairs, min_trades)
    pooled["pass"] = (base(pooled, pooled_min_trades) & (pooled["breadth"] >= min_breadth) &
                      (pooled["ex_top2"] > 0))
    return (pairs.sort_values("t", ascending=False).reset_index(drop=True),
            pooled.sort_values("t", ascending=False).reset_index(drop=True))


def _params_by_label(label: str) -> StrategyParams | None:
    return next((p for p in PARAM_GRID if p.label() == label), None)


def load_config() -> dict:
    try:
        with open(STRATEGY_FILE, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def decide(tab: pd.DataFrame, current: dict,
           pooled: pd.DataFrame | None = None) -> tuple[dict, list[str]]:
    """নতুন strategy_config + পরিবর্তনের বাংলা তালিকা।"""
    cfg = json.loads(json.dumps(current)) if current else {}
    per = cfg.setdefault("per_symbol", {})
    changes = []
    if pooled is not None and not pooled.empty:
        if cfg.get("default"):                       # default demote?
            lab = StrategyParams(**cfg["default"]).label()
            row = pooled[pooled["config"] == lab]
            if not row.empty and row["last100"].iloc[0] < 0:
                del cfg["default"]
                changes.append(f"⬇️ default {lab} বাদ (শেষ ১০০ trade-এ গড় "
                               f"{row['last100'].iloc[0]:+.2f}R) — আগের DEFAULT-এ ফেরত")
        ok = pooled[pooled["pass"]]
        if not ok.empty:
            best = ok.iloc[0]
            p = _params_by_label(best["config"])
            if p is not None and cfg.get("default") != p.to_dict():
                cfg["default"] = p.to_dict()
                changes.append(f"⬆️ সব symbol-এর default → {best['config']} (pooled n={best['n']}, "
                               f"{best['mean_R']:+.2f}R, t={best['t']:.1f}, "
                               f"breadth {best['breadth']:.0%})")
    if tab.empty:
        cfg["learned_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        return cfg, changes
    # demote: promote করা জোড়া এখন খারাপ
    for sym in list(per):
        label = StrategyParams(**per[sym]).label()
        row = tab[(tab["symbol"] == sym) & (tab["config"] == label)]
        if not row.empty and row["last50"].iloc[0] < 0:
            del per[sym]
            changes.append(f"⬇️ {sym}: {label} বাদ (শেষ ৫০ trade-এ গড় R {row['last50'].iloc[0]:+.2f})")
    # promote: প্রতি symbol-এ পাস করা সেরা (t সবচেয়ে বেশি) variant
    for sym, g in tab[tab["pass"]].groupby("symbol"):
        best = g.sort_values("t", ascending=False).iloc[0]
        p = _params_by_label(best["config"])
        if p is None:
            continue
        if per.get(sym) != p.to_dict():
            per[sym] = p.to_dict()
            changes.append(f"⬆️ {sym}: {best['config']} promote (n={best['n']}, "
                           f"গড় {best['mean_R']:+.2f}R, PF {best['pf']:.2f}, t={best['t']:.1f})")
    cfg["learned_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    return cfg, changes


def save_config(cfg: dict):
    tmp = STRATEGY_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2, ensure_ascii=False)
    os.replace(tmp, STRATEGY_FILE)


def summary_text(tab: pd.DataFrame, t_crit: float, changes: list[str], top=5,
                 pooled: pd.DataFrame | None = None) -> str:
    if tab.empty:
        return "🎓 এখনো কোনো shadow trade বন্ধ হয়নি — data জমছে।"
    n_tr = int(tab["n"].sum())
    lines = [f"🎓 <b>Learning রিপোর্ট</b>: {n_tr} shadow trade, {len(tab)} জোড়া "
             f"(Holm সংশোধন, ভুল-সীমা ৫%)",
             f"পাস: জোড়া {int(tab['pass'].sum())}টা"
             + (f", pooled variant {int(pooled['pass'].sum())}টা" if pooled is not None
                and not pooled.empty else "")]
    if pooled is not None and not pooled.empty:
        lines.append("<b>Variant (সব symbol মিলিয়ে):</b>")
        for _, r in pooled.head(3).iterrows():
            lines.append(f"{'✅' if r['pass'] else '·'} {r['config']}: n={r['n']} "
                         f"{r['mean_R']:+.3f}R t={r['t']:.1f} breadth {r['breadth']:.0%}")
        lines.append("<b>সেরা জোড়া:</b>")
    for _, r in tab.head(top).iterrows():
        lines.append(f"{'✅' if r['pass'] else '·'} {r['symbol']} {r['config']}: n={r['n']} "
                     f"{r['mean_R']:+.2f}R PF {r['pf']:.2f} t={r['t']:.1f}")
    lines += changes or ["কোনো পরিবর্তন নেই (যথেষ্ট প্রমাণ জমেনি)।"]
    return "\n".join(lines)


def run_learning(apply: bool, min_trades=50, min_days=30, n_symbols: int | None = None):
    """return: (pair_table, t_crit_approx, changes, pooled_table)"""
    trades = load_trades()
    tab, pooled = evaluate_v2(trades, min_trades, min_days, n_symbols=n_symbols)
    n_fam = max(len(tab), len(PARAM_GRID) * (n_symbols or 0)) + len(pooled)
    t_crit = _norm_ppf(1 - 0.05 / max(n_fam, 1))     # রিপোর্টের জন্য (সবচেয়ে কঠোর ধাপ)
    cur = load_config()
    new, changes = decide(tab, cur, pooled)
    if apply and changes:
        save_config(new)
    return tab, t_crit, changes, pooled


def _backfill_history():
    """repo-র ঐতিহাসিক CSV-তে shadow চালিয়ে pipeline দেখাও (promotion-এ গোনা হয় না)।"""
    from learning.shadow import ShadowLearner, backfill
    from run_v2_research import load_any_csv, SYMBOLS
    if os.path.exists(BACKFILL_CSV):
        os.remove(BACKFILL_CSV)
    sl = ShadowLearner(trades_csv=BACKFILL_CSV, state_json=os.path.join(HERE, "_bf_state.json"),
                       source="backfill")
    for s in SYMBOLS:
        p = os.path.join(ROOT, "data", f"{s}_real.csv")
        if os.path.exists(p):
            from settings import CONFIG
            from strategy.trend import resample_closed
            n = backfill(s, resample_closed(load_any_csv(p), CONFIG.bot.timeframe), sl)
            print(f"  {s}: {n} shadow trade")
    try:
        os.remove(os.path.join(HERE, "_bf_state.json"))
    except OSError:
        pass
    tr = load_trades(BACKFILL_CSV, include_backfill=True)
    tab, pooled = evaluate_v2(tr, min_days=0, n_symbols=len(SYMBOLS))
    t_crit = _norm_ppf(1 - 0.05 / (len(PARAM_GRID) * len(SYMBOLS) + len(PARAM_GRID)))
    return tab, t_crit, pooled


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--backfill", action="store_true")
    a = ap.parse_args()
    pd.set_option("display.width", 160)
    if a.backfill:
        print("⏳ ঐতিহাসিক data-তে shadow learning (শুধু pipeline test)...")
        tab, t_crit, pooled = _backfill_history()
        changes = []
    else:
        tab, t_crit, changes, pooled = run_learning(a.apply, n_symbols=10)
    ff = lambda x: f"{x:.3f}"
    if not pooled.empty:
        print("── Variant (সব symbol মিলিয়ে) ──")
        print(pooled[["config", "n", "symbols", "breadth", "ex_top2", "mean_R", "pf", "t", "holm",
                      "pass"]].to_string(index=False, float_format=ff))
    if not tab.empty:
        print("── সেরা জোড়া ──")
        cols = ["symbol", "config", "n", "mean_R", "total_R", "win", "pf", "t", "days", "pass"]
        print(tab[cols].head(10).to_string(index=False, float_format=ff))
    print(summary_text(tab, t_crit, changes, pooled=pooled)
          .replace("<b>", "").replace("</b>", ""))


if __name__ == "__main__":
    main()
