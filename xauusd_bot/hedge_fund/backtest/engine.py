"""
Backtesting Engine (event-driven, cost-aware)  -- সব হিসাব PRICE UNIT-এ
=====================================================================
পুরো pipeline simulate করে: features -> alpha -> risk -> portfolio -> execution,
বাস্তব spread/slippage/commission সহ। SL/TP দিয়ে trade অটো ক্লোজ হয়।

দুটো mode:
  - run_simple(): এক পাসে পুরো ডেটায় backtest
  - run_walk_forward(): rolling train/test (overfitting-প্রতিরোধী, gold standard)
"""
import numpy as np
import pandas as pd

from settings import CONFIG
from features.engineering import build_features
from alpha.model import AlphaModel
from risk.manager import RiskManager
from portfolio.construction import build_order
from costs.transaction import round_turn_cost_price, cost_in_money, expected_edge_covers_cost
from backtest import metrics
from utils.logger import get_logger

log = get_logger("backtest")


def _simulate(df_sig: pd.DataFrame, start_capital: float) -> dict:
    """একটা signal-যুক্ত DataFrame-এ trade simulate করে (price units)।"""
    c = CONFIG
    from instruments import offline_spec
    contract = offline_spec(c.data.symbol).contract_size   # per-symbol
    equity = start_capital
    rm = RiskManager(start_capital)

    position = None
    equity_curve = [equity]
    returns = []
    trade_pnls = []

    closes = df_sig["close"].values
    highs = df_sig["high"].values
    lows = df_sig["low"].values
    atrs = pd.Series(df_sig["atr"].values).bfill().fillna(1.0).values
    signals = df_sig["signal"].values
    scores = df_sig["alpha_score"].values

    for i in range(1, len(df_sig)):
        # ---- খোলা position থাকলে SL/TP চেক ----
        if position is not None:
            exit_price = None
            if position["dir"] == "BUY":
                if lows[i] <= position["sl"]:
                    exit_price = position["sl"]
                elif highs[i] >= position["tp"]:
                    exit_price = position["tp"]
            else:  # SELL
                if highs[i] >= position["sl"]:
                    exit_price = position["sl"]
                elif lows[i] <= position["tp"]:
                    exit_price = position["tp"]

            if exit_price is not None:
                move = exit_price - position["entry"]      # price move (ডলার)
                if position["dir"] == "SELL":
                    move = -move
                gross = move * contract * position["lot"]
                cost = (round_turn_cost_price() * contract * position["lot"] +
                        c.cost.commission_per_lot * position["lot"])
                pnl = gross - cost
                equity += pnl
                trade_pnls.append(pnl)
                position = None

        rm.update_equity(equity)

        # ---- নতুন trade খোলার সিদ্ধান্ত ----
        if position is None and signals[i] in ("BUY", "SELL"):
            decision = rm.evaluate(equity, open_trades=0, auto_day=False)
            atr_price = max(0.10, atrs[i])                 # ATR ইতিমধ্যে price-এ
            if decision.allow_trade and expected_edge_covers_cost(
                    scores[i], atr_price, c.risk.atr_tp_mult, c.exec.lot_min):
                order = build_order(signals[i], equity, atr_price,
                                    decision.size_multiplier)
                entry = closes[i]
                if order.direction == "BUY":
                    sl = entry - order.sl_price
                    tp = entry + order.tp_price
                else:
                    sl = entry + order.sl_price
                    tp = entry - order.tp_price
                position = {"dir": order.direction, "entry": entry,
                            "sl": sl, "tp": tp, "lot": order.lot}

        equity_curve.append(equity)
        prev = equity_curve[-2]
        returns.append((equity - prev) / prev if prev > 0 else 0.0)

    return {
        "equity": pd.Series(equity_curve),
        "returns": pd.Series(returns),
        "trade_pnls": trade_pnls,
        "final_equity": equity,
    }


def run_simple(df: pd.DataFrame, n_trials: int = 1) -> dict:
    feat = build_features(df)
    alpha = AlphaModel()
    alpha.fit(feat)
    sig = alpha.generate(feat).dropna(subset=["atr"]).reset_index(drop=True)
    res = _simulate(sig, CONFIG.backtest.initial_capital)
    res["stats"] = metrics.summarize(res["equity"], res["returns"],
                                     res["trade_pnls"], n_trials=n_trials)
    res["signals"] = sig
    return res


def run_walk_forward(df: pd.DataFrame) -> dict:
    """
    Walk-forward: প্রতিটা ব্লকে আগের data-তে ML train করে, পরের (unseen)
    block-এ test করি। leakage এড়াতে embargo gap রাখি। overfitting-এর
    বিরুদ্ধে gold standard।
    """
    c = CONFIG.backtest
    feat_all = build_features(df).reset_index(drop=True)
    n = len(feat_all)
    train, test, embargo = c.wf_train, c.wf_test, c.wf_embargo

    all_returns, all_trades = [], []
    equity = c.initial_capital
    equity_points = [equity]
    fold_summary = []           # প্রতি fold-এর শুরু/শেষ equity (visualization)
    fold = 0
    start = 0
    while start + train + embargo + test <= n:
        tr = feat_all.iloc[start:start + train].copy()
        te = feat_all.iloc[start + train + embargo:
                           start + train + embargo + test].copy()
        eq_before = equity
        alpha = AlphaModel()
        alpha.fit(tr)                       # শুধু অতীত data-তে train
        te_sig = alpha.generate(te).dropna(subset=["atr"]).reset_index(drop=True)
        res = _simulate(te_sig, equity)
        equity = res["final_equity"]
        equity_points.append(equity)
        fold_summary.append({
            "fold": fold + 1,
            "eq_before": eq_before,
            "eq_after": equity,
            "ret": (equity / eq_before - 1) if eq_before else 0.0,
            "trades": len(res["trade_pnls"]),
        })
        all_returns.extend(res["returns"].tolist())
        all_trades.extend(res["trade_pnls"])
        fold += 1
        start += test
    eq = pd.Series(equity_points)
    ret = pd.Series(all_returns)
    # DSR-এ fold সংখ্যা নয় — আসল চেষ্টা করা config সংখ্যা (tune_best: 4×18=72)
    stats = metrics.summarize(eq, ret, all_trades,
                              n_trials=max(1, CONFIG.backtest.n_trials_tried))
    log.info(f"Walk-forward folds: {fold}")
    return {"equity": eq, "returns": ret, "trade_pnls": all_trades,
            "final_equity": equity, "stats": stats, "folds": fold,
            "fold_summary": fold_summary}


def monte_carlo(trade_pnls: list, start_capital: float, runs: int = 500) -> dict:
    """Trade ক্রম এলোমেলো করে worst-case drawdown ও ভাগ্য-নির্ভরতা মাপে।"""
    if not trade_pnls:
        return {}
    rng = np.random.default_rng(7)
    finals, max_dds = [], []
    arr = np.array(trade_pnls)
    n = len(arr)
    for _ in range(runs):
        # bootstrap: replacement সহ resample => final value-ও ভিন্ন হয়
        sample = rng.choice(arr, size=n, replace=True)
        eq = start_capital + np.cumsum(sample)
        eq = np.concatenate([[start_capital], eq])
        finals.append(eq[-1])
        roll_max = np.maximum.accumulate(eq)
        max_dds.append(((eq - roll_max) / roll_max).min())
    finals = np.array(finals)
    return {
        "median_final": float(np.median(finals)),
        "p5_final": float(np.percentile(finals, 5)),
        "p95_final": float(np.percentile(finals, 95)),
        "worst_drawdown": float(np.min(max_dds)),
        "prob_profit": float((finals > start_capital).mean()),
    }
