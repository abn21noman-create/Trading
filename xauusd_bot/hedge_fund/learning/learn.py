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


def _params_by_label(label: str) -> StrategyParams | None:
    return next((p for p in PARAM_GRID if p.label() == label), None)


def load_config() -> dict:
    try:
        with open(STRATEGY_FILE, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def decide(tab: pd.DataFrame, current: dict) -> tuple[dict, list[str]]:
    """নতুন strategy_config + পরিবর্তনের বাংলা তালিকা।"""
    cfg = json.loads(json.dumps(current)) if current else {}
    per = cfg.setdefault("per_symbol", {})
    changes = []
    if tab.empty:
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


def summary_text(tab: pd.DataFrame, t_crit: float, changes: list[str], top=5) -> str:
    if tab.empty:
        return "🎓 এখনো কোনো shadow trade বন্ধ হয়নি — data জমছে।"
    n_tr = int(tab["n"].sum())
    lines = [f"🎓 <b>Learning রিপোর্ট</b>: {n_tr} shadow trade, {len(tab)} জোড়া, "
             f"পাস-সীমা t ≥ {t_crit:.2f}",
             f"পাস: {int(tab['pass'].sum())}টা"]
    for _, r in tab.head(top).iterrows():
        lines.append(f"{'✅' if r['pass'] else '·'} {r['symbol']} {r['config']}: n={r['n']} "
                     f"{r['mean_R']:+.2f}R PF {r['pf']:.2f} t={r['t']:.1f}")
    lines += changes or ["কোনো পরিবর্তন নেই (যথেষ্ট প্রমাণ জমেনি)।"]
    return "\n".join(lines)


def run_learning(apply: bool, min_trades=50, min_days=30, n_symbols: int | None = None):
    trades = load_trades()
    n_tested = len(PARAM_GRID) * n_symbols if n_symbols else None
    tab, t_crit = evaluate(trades, min_trades, min_days, n_tested=n_tested)
    cur = load_config()
    new, changes = decide(tab, cur)
    if apply and changes:
        save_config(new)
    return tab, t_crit, changes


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
            n = backfill(s, load_any_csv(p), sl)
            print(f"  {s}: {n} shadow trade")
    try:
        os.remove(os.path.join(HERE, "_bf_state.json"))
    except OSError:
        pass
    tr = load_trades(BACKFILL_CSV, include_backfill=True)
    tab, t_crit = evaluate(tr, min_days=0, n_tested=len(PARAM_GRID) * len(SYMBOLS))
    return tab, t_crit


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--backfill", action="store_true")
    a = ap.parse_args()
    pd.set_option("display.width", 160)
    if a.backfill:
        print("⏳ ঐতিহাসিক data-তে shadow learning (শুধু pipeline test)...")
        tab, t_crit = _backfill_history()
        changes = []
    else:
        tab, t_crit, changes = run_learning(a.apply)
    if not tab.empty:
        cols = ["symbol", "config", "n", "mean_R", "total_R", "win", "pf", "t", "days", "pass"]
        print(tab[cols].head(20).to_string(index=False, float_format=lambda x: f"{x:.2f}"))
    print(summary_text(tab, t_crit, changes).replace("<b>", "").replace("</b>", ""))


if __name__ == "__main__":
    main()
