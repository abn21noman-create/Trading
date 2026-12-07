"""
🔬 Strategy v2 — সৎ যাচাই (walk-forward + untouched holdout + দ্বিগুণ খরচ + PBO)
================================================================================
চালাতে:   python run_v2_research.py               (repo-র data/*_real.csv)
          python run_v2_research.py --extra a.csv  (অতিরিক্ত XAUUSD CSV, ঐচ্ছিক)

ধাপ (প্রতিটা symbol-এ):
  1. শেষ 25% data = HOLDOUT — কোনো বাছাইয়ে ব্যবহার হয় না, শেষে একবারই দেখা।
  2. প্রথম 75%-এ rolling walk-forward: train-এ ১২টা config থেকে সেরা বাছাই,
     embargo-র পর test-এ চালাই (out-of-sample)।
  3. DEFAULT config (আগেই ঠিক করা, বাছাই করা নয়) — 75% অংশ, holdout,
     এবং holdout-এ দ্বিগুণ খরচ।
  4. সব ১২ config-এর ফল (কয়টা লাভজনক?) + PBO (CSCV) + DSR (N=12)।
ফলাফল: v2_research_results.json (gitignored) ও কনসোলে টেবিল।
"""
from __future__ import annotations

import argparse
import json
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from instruments import offline_spec  # noqa: E402
from strategy.trend import PARAM_GRID, DEFAULT_PARAMS, compute_signals  # noqa: E402
from backtest.v2 import (BTConfig, run_backtest, stats, walk_forward,  # noqa: E402
                         daily_returns, pbo_cscv, deflated_sharpe)

SYMBOLS = ["XAUUSDm", "XAGUSDm", "EURUSDm", "GBPUSDm", "USDJPYm", "AUDUSDm",
           "BTCUSDm", "ETHUSDm", "US30m", "USTECm"]


def load_any_csv(path: str) -> pd.DataFrame:
    """repo CSV, MT5 export (<DATE>\\t<TIME>...), বা unix-ts CSV — সব পড়ে।"""
    with open(path, encoding="utf-8", errors="ignore") as f:
        head = f.readline()
    if "<DATE>" in head:
        raw = pd.read_csv(path, sep="\t")
        raw.columns = [c.strip("<>").lower() for c in raw.columns]
        t = pd.to_datetime(raw["date"] + " " + raw["time"], format="%Y.%m.%d %H:%M:%S", utc=True)
        df = pd.DataFrame({"time": t, "open": raw["open"], "high": raw["high"],
                           "low": raw["low"], "close": raw["close"]})
    elif head.count(",") >= 5 and not any(ch.isalpha() for ch in head.split(",")[0]):
        raw = pd.read_csv(path, header=None)
        t = pd.to_datetime(raw[0] + " " + raw[1], format="%Y.%m.%d %H:%M", utc=True)
        df = pd.DataFrame({"time": t, "open": raw[2], "high": raw[3],
                           "low": raw[4], "close": raw[5]})
    else:
        raw = pd.read_csv(path)
        raw.columns = [c.lower() for c in raw.columns]
        tcol = next(c for c in raw.columns if c in ("time", "datetime", "timestamp", "ts", "date"))
        if pd.api.types.is_numeric_dtype(raw[tcol]):
            t = pd.to_datetime(raw[tcol], unit="s", utc=True)
        else:
            t = pd.to_datetime(raw[tcol], utc=True)
        df = pd.DataFrame({"time": t, "open": raw["open"], "high": raw["high"],
                           "low": raw["low"], "close": raw["close"]})
    df = df.dropna().sort_values("time").drop_duplicates("time").reset_index(drop=True)
    # flat (বাজার বন্ধ) bar বাদ: O=H=L=C
    flat = (df["high"] == df["low"])
    return df[~flat].reset_index(drop=True)


_TF = {"M15": "15min", "M30": "30min", "H1": "1h", "H4": "4h"}


def resample(df: pd.DataFrame, tf: str) -> pd.DataFrame:
    """ছোট timeframe থেকে বড় timeframe (যেমন M15 -> H1)। আগে থেকেই বড় হলে অপরিবর্তিত।"""
    from strategy.trend import bar_minutes
    rule = _TF[tf.upper()]
    if bar_minutes(df) >= pd.Timedelta(rule).total_seconds() / 60:
        return df
    g = df.set_index("time").resample(rule, label="left", closed="left")
    out = pd.DataFrame({"open": g["open"].first(), "high": g["high"].max(),
                        "low": g["low"].min(), "close": g["close"].last()}).dropna()
    return out.reset_index()


def evaluate_symbol(df: pd.DataFrame, symbol: str, cfg: BTConfig) -> dict:
    spec = offline_spec(symbol)
    n = len(df)
    hold_a = int(n * 0.75)
    # timeframe অনুযায়ী window (bar সংখ্যা)
    train = max(600, int(hold_a * 0.40)); test = max(150, int(hold_a * 0.15))
    out = {"symbol": symbol, "bars": n, "from": str(df["time"].iloc[0]),
           "to": str(df["time"].iloc[-1]), "holdout_from": str(df["time"].iloc[hold_a])}

    # 1) walk-forward (শুধু প্রথম 75%)
    wf = walk_forward(df, spec, PARAM_GRID, cfg, train, test, embargo=10, end=hold_a)
    out["wf"] = wf["stats"]; out["wf_folds"] = wf["folds"]

    # 2) DEFAULT config: development অংশ, holdout, holdout×2 খরচ
    sig = compute_signals(df, DEFAULT_PARAMS, spec.session_hours_utc)
    dev = run_backtest(df, spec, DEFAULT_PARAMS, cfg, 0, hold_a, sig)
    hold = run_backtest(df, spec, DEFAULT_PARAMS, cfg, hold_a, n, sig)
    cfg2 = BTConfig(**{**cfg.__dict__, "cost_mult": 2.0})
    hold2 = run_backtest(df, spec, DEFAULT_PARAMS, cfg2, hold_a, n, sig)
    out["default_dev"] = stats(dev, cfg.initial_capital)
    out["default_holdout"] = stats(hold, cfg.initial_capital)
    out["default_holdout_2xcost"] = stats(hold2, cfg.initial_capital)

    # 3) WF-এর শেষ বাছাই holdout-এ (একবারই)
    if wf.get("last_choice"):
        chosen = next(p for p in PARAM_GRID if p.label() == wf["last_choice"])
        hc = run_backtest(df, spec, chosen, cfg, hold_a, n)
        out["wf_choice_holdout"] = {"config": chosen.label(), **stats(hc, cfg.initial_capital)}

    # 4) grid dispersion + PBO + DSR (development অংশে)
    rets = {}; trial_sr = []; grid_rows = []
    for p in PARAM_GRID:
        r = run_backtest(df, spec, p, cfg, 0, hold_a)
        st = stats(r, cfg.initial_capital)
        dr = daily_returns(r.equity)
        rets[p.label()] = dr
        trial_sr.append(float(dr.mean() / dr.std()) if dr.std() > 0 else 0.0)
        grid_rows.append({"config": p.label(), "return": st["return"],
                          "sharpe": st["sharpe_daily_ann"], "trades": st["trades"]})
    out["grid"] = grid_rows
    out["grid_profitable"] = f"{sum(1 for g in grid_rows if g['return'] > 0)}/{len(grid_rows)}"
    out["pbo"] = pbo_cscv(pd.DataFrame(rets))
    out["dsr_default_dev_N12"] = deflated_sharpe(daily_returns(dev.equity), trial_sr, len(PARAM_GRID))
    return out


def _fmt(st):
    if not st:
        return "—"
    return (f"{st['return']*100:+6.2f}% | Sh {st['sharpe_daily_ann']:+5.2f} | "
            f"DD {st['max_dd_bar']*100:5.2f}% | PF {st['profit_factor']:.2f} | "
            f"n={st['trades']}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--extra", nargs="*", default=[], help="অতিরিক্ত XAUUSD CSV (যেকোনো সময়কাল)")
    ap.add_argument("--risk", type=float, default=0.005)
    ap.add_argument("--capital", type=float, default=5000.0)
    ap.add_argument("--timeframe", default="", help="যেমন H1 — data resample করে পরীক্ষা")
    ap.add_argument("--account", default="", help="standard/pro/raw/zero (Exness খরচ)")
    ap.add_argument("--out", default=os.path.join(HERE, "v2_research_results.json"))
    a = ap.parse_args()
    cfg = BTConfig(risk_frac=a.risk, initial_capital=a.capital)
    if a.account:
        os.environ["BROKER_ACCOUNT_TYPE"] = a.account
        print(f"💳 account type: {a.account}")

    results = []
    datasets = [(s, os.path.join(HERE, "data", f"{s}_real.csv")) for s in SYMBOLS]
    datasets += [("XAUUSDm", p) for p in a.extra]
    for sym, path in datasets:
        if not os.path.exists(path):
            continue
        df = load_any_csv(path)
        if a.timeframe:
            df = resample(df, a.timeframe)
        r = evaluate_symbol(df, sym, cfg)
        r["file"] = os.path.basename(path)
        results.append(r)
        print(f"\n=== {sym} [{r['file']}] {r['from'][:10]} → {r['to'][:10]} ({r['bars']} bars)")
        print(f"  WF (OOS, 12 trials):       {_fmt(r['wf'])}")
        print(f"  DEFAULT dev (75%):         {_fmt(r['default_dev'])}")
        print(f"  DEFAULT HOLDOUT:           {_fmt(r['default_holdout'])}")
        print(f"  DEFAULT HOLDOUT 2× cost:   {_fmt(r['default_holdout_2xcost'])}")
        if "wf_choice_holdout" in r:
            print(f"  WF-choice HOLDOUT ({r['wf_choice_holdout']['config']}): "
                  f"{_fmt(r['wf_choice_holdout'])}")
        print(f"  grid profitable: {r['grid_profitable']} | PBO={r['pbo']:.2f} | "
              f"DSR(default,N=12)={r['dsr_default_dev_N12']:.2f}")

    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=1, default=str)
    print(f"\n✅ saved {a.out}")


if __name__ == "__main__":
    main()
