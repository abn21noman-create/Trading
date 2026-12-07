"""
🔍 BACKTEST DIAGNOSTICS (কোড রিভিউ যাচাই)
=========================================
মূল run_backtest.py-কে বদলায় না — শুধু একই engine/alpha ব্যবহার করে কিছু
অতিরিক্ত পরীক্ষা চালায়, যাতে রিভিউতে পাওয়া সমস্যাগুলো সংখ্যায় দেখা যায়:

  A) Walk-forward-এর আসল (bar-level) max drawdown বনাম রিপোর্ট করা (fold-level)
  B) "দৈনিক" লস লিমিট আসলে দৈনিক নয় — প্রতিদিন reset করলে ফল কী হয়
  C) Buy & Hold (শুধু gold কিনে রাখা) — একই out-of-sample সময়ে
  D) AI/ML/RL অংশগুলো আসলে কিছু যোগ করছে কিনা (lean বনাম full)
  E) খরচ দ্বিগুণ হলে (news/rollover spread) কী হয়

চালাতে:  python diagnose_backtest.py            (XAUUSD history CSV)
         python diagnose_backtest.py data/XAUUSDm_real.csv
"""
import sys
import json
import warnings
import logging

warnings.filterwarnings("ignore")

import numpy as np
import pandas as pd

from settings import CONFIG
from features.engineering import build_features
from alpha.model import AlphaModel
from risk.manager import RiskManager
from portfolio.construction import build_order
from costs.transaction import round_turn_cost_price, expected_edge_covers_cost
from backtest import metrics
from backtest.engine import run_simple, run_walk_forward

logging.disable(logging.INFO)


def load_csv(path: str) -> pd.DataFrame:
    df = pd.read_csv(path)
    df.columns = [c.lower().strip() for c in df.columns]
    df["time"] = pd.to_datetime(df["time"], utc=True, errors="coerce")
    if "volume" not in df.columns:
        df["volume"] = 0
    return df.dropna(subset=["time", "open", "high", "low", "close"]).reset_index(drop=True)


def simulate(df_sig: pd.DataFrame, start_capital: float, daily_reset: bool = False) -> dict:
    """backtest/engine.py::_simulate-এর হুবহু কপি + ঐচ্ছিক দৈনিক reset ও block-count।"""
    c = CONFIG
    contract = c.cost.contract_size
    equity = start_capital
    rm = RiskManager(start_capital)
    position = None
    curve = [equity]
    pnls = []
    blocked_daily = 0
    closes, highs, lows = df_sig["close"].values, df_sig["high"].values, df_sig["low"].values
    atrs = pd.Series(df_sig["atr"].values).bfill().fillna(1.0).values
    signals, scores = df_sig["signal"].values, df_sig["alpha_score"].values
    days = pd.to_datetime(df_sig["time"], utc=True).dt.date.values
    for i in range(1, len(df_sig)):
        if daily_reset and days[i] != days[i - 1]:
            rm.start_new_day(equity)
        if position is not None:
            exit_price = None
            if position["dir"] == "BUY":
                if lows[i] <= position["sl"]:
                    exit_price = position["sl"]
                elif highs[i] >= position["tp"]:
                    exit_price = position["tp"]
            else:
                if highs[i] >= position["sl"]:
                    exit_price = position["sl"]
                elif lows[i] <= position["tp"]:
                    exit_price = position["tp"]
            if exit_price is not None:
                move = exit_price - position["entry"]
                if position["dir"] == "SELL":
                    move = -move
                gross = move * contract * position["lot"]
                cost = (round_turn_cost_price() * contract * position["lot"] +
                        c.cost.commission_per_lot * position["lot"])
                equity += gross - cost
                pnls.append(gross - cost)
                position = None
        rm.update_equity(equity)
        if position is None and signals[i] in ("BUY", "SELL"):
            decision = rm.evaluate(equity, open_trades=0, auto_day=False)
            if not decision.allow_trade and "দৈনিক" in decision.reason:
                blocked_daily += 1
            atr_price = max(0.10, atrs[i])
            if decision.allow_trade and expected_edge_covers_cost(
                    scores[i], atr_price, c.risk.atr_tp_mult, c.exec.lot_min):
                order = build_order(signals[i], equity, atr_price, decision.size_multiplier)
                entry = closes[i]
                if order.direction == "BUY":
                    sl, tp = entry - order.sl_price, entry + order.tp_price
                else:
                    sl, tp = entry + order.sl_price, entry - order.tp_price
                position = {"dir": order.direction, "entry": entry, "sl": sl, "tp": tp,
                            "lot": order.lot}
        curve.append(equity)
    return {"curve": curve, "pnls": pnls, "final": equity, "blocked_daily": blocked_daily}


def walk_forward(feat_all: pd.DataFrame, daily_reset: bool = False) -> dict:
    """run_walk_forward-এর মতোই, কিন্তু bar-level equity curve রাখে।"""
    b = CONFIG.backtest
    n = len(feat_all)
    equity = b.initial_capital
    full_curve, fold_pts, pnls = [equity], [equity], []
    folds = folds_daily_stop = 0
    first_test_idx = last_test_idx = None
    start = 0
    while start + b.wf_train + b.wf_embargo + b.wf_test <= n:
        tr = feat_all.iloc[start:start + b.wf_train].copy()
        lo = start + b.wf_train + b.wf_embargo
        te = feat_all.iloc[lo:lo + b.wf_test].copy()
        first_test_idx = lo if first_test_idx is None else first_test_idx
        last_test_idx = lo + b.wf_test - 1
        alpha = AlphaModel()
        alpha.fit(tr)
        te_sig = alpha.generate(te).dropna(subset=["atr"]).reset_index(drop=True)
        res = simulate(te_sig, equity, daily_reset=daily_reset)
        full_curve.extend(res["curve"][1:])
        equity = res["final"]
        fold_pts.append(equity)
        pnls.extend(res["pnls"])
        folds += 1
        folds_daily_stop += int(res["blocked_daily"] > 0)
        start += b.wf_test
    curve = pd.Series(full_curve)
    rets = curve.pct_change().fillna(0)
    return {
        "return": equity / b.initial_capital - 1,
        "sharpe": metrics.sharpe(rets),
        "maxdd_bar_level": metrics.max_drawdown(curve),
        "maxdd_fold_level": metrics.max_drawdown(pd.Series(fold_pts)),
        "trades": len(pnls),
        "win_rate": metrics.win_rate(pnls),
        "profit_factor": metrics.profit_factor(pnls),
        "folds": folds,
        "folds_hit_3pct_stop": folds_daily_stop,
        "first_test_idx": first_test_idx,
        "last_test_idx": last_test_idx,
    }


def set_params(d: dict):
    for path, val in d.items():
        obj = CONFIG
        parts = path.split(".")
        for p in parts[:-1]:
            obj = getattr(obj, p)
        setattr(obj, parts[-1], val)


def fmt(r: dict) -> str:
    return (f"ret {r['return']*100:+6.2f}% | Sharpe {r['sharpe']:+5.2f} | "
            f"maxDD(bar) {r['maxdd_bar_level']*100:6.2f}% | maxDD(fold) "
            f"{r['maxdd_fold_level']*100:6.2f}% | trades {r['trades']:3d} | "
            f"win {r['win_rate']*100:4.1f}% | PF {r['profit_factor']:.2f} | "
            f"3%-stop folds {r['folds_hit_3pct_stop']}/{r['folds']}")


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else "data/XAUUSD_history.csv"
    try:
        from run_optimize import apply_best_params
        apply_best_params()
    except Exception:
        pass
    base = {k: getattr(getattr(CONFIG, k.split(".")[0]), k.split(".")[1])
            for k in ("cost.spread_price", "cost.slippage_price",
                      "alpha.use_ml", "alpha.use_rl", "alpha.use_ppo",
                      "alpha.use_ensemble", "alpha.use_adaptive", "alpha.use_deep")}

    df = load_csv(path)
    feat = build_features(df).reset_index(drop=True)
    print("=" * 78)
    print(f" DATA: {path} | {len(df)} bars | {df['time'].iloc[0]} → {df['time'].iloc[-1]}")
    print("=" * 78)
    out = {"data": path, "bars": len(df)}

    simple = run_simple(df)["stats"]
    wf_orig = run_walk_forward(df)["stats"]
    out["original_simple"] = simple
    out["original_walk_forward"] = wf_orig
    print(f"[0] মূল pipeline  SIMPLE(in-sample): ret {simple['total_return']*100:+.2f}% "
          f"Sharpe {simple['sharpe']:.2f} DSR {simple['deflated_sharpe_prob']:.2f}")
    print(f"    মূল pipeline  WALK-FORWARD   : ret {wf_orig['total_return']*100:+.2f}% "
          f"Sharpe {wf_orig['sharpe']:.2f} maxDD {wf_orig['max_drawdown']*100:.2f}% "
          f"DSR {wf_orig['deflated_sharpe_prob']:.2f}")

    full = walk_forward(feat)
    out["A_full_wf"] = full
    print(f"[A] full (bar-level)            : {fmt(full)}")

    daily = walk_forward(feat, daily_reset=True)
    out["B_daily_reset"] = daily
    print(f"[B] দৈনিক reset ঠিক করলে        : {fmt(daily)}")

    c0 = feat["close"].iloc[full["first_test_idx"]]
    c1 = feat["close"].iloc[full["last_test_idx"]]
    bh = c1 / c0 - 1
    out["C_buy_hold_same_period"] = bh
    print(f"[C] Buy & Hold (একই OOS সময়)    : gold দাম {bh*100:+.2f}% "
          f"({c0:.2f} → {c1:.2f})")

    set_params({"alpha.use_ml": False, "alpha.use_rl": False, "alpha.use_ppo": False,
                "alpha.use_ensemble": False, "alpha.use_adaptive": False,
                "alpha.use_deep": False})
    lean = walk_forward(feat)
    out["D_lean_no_ai"] = lean
    print(f"[D] lean (কোনো ML/RL/PPO নেই)   : {fmt(lean)}")
    set_params(base)

    set_params({"cost.spread_price": base["cost.spread_price"] * 2,
                "cost.slippage_price": base["cost.slippage_price"] * 2})
    costly = walk_forward(feat)
    out["E_double_costs"] = costly
    print(f"[E] খরচ দ্বিগুণ                  : {fmt(costly)}")
    set_params(base)

    with open("diagnose_results.json", "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2, ensure_ascii=False, default=float)
    print("\n💾 diagnose_results.json সেভ হলো।")


if __name__ == "__main__":
    main()
