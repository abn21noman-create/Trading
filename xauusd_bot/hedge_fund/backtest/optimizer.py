"""
🔧 Parameter Optimizer (overfitting-প্রতিরোধী)
=============================================
লক্ষ্য: এমন parameter খুঁজে বের করা যা **walk-forward (out-of-sample)**-এ
ভালো করে — শুধু in-sample নয়। এটাই overfitting এড়ানোর আসল উপায়।

পদ্ধতি:
  - প্রতিটা candidate parameter-set walk-forward backtest করি
  - score = walk-forward Sharpe, কিন্তু overfit-কে শাস্তি দিই:
        objective = wf_sharpe  -  penalty * max(0, in_sample_sharpe - wf_sharpe)
    (in-sample আর out-of-sample-এর ফারাক বেশি => penalty বেশি)
  - Deflated Sharpe ও সর্বনিম্ন trade-সংখ্যাও বিবেচনা করি

দুই search mode:
  - "random": দ্রুত, নির্দিষ্ট সংখ্যক random combination (recommended)
  - "grid":   সব combination (ছোট গ্রিডে; ধীর)

⚠️ মনে রাখবেন: optimization নিজেই multiple-testing bias আনে। তাই শেষে
সবসময় একটা untouched validation অংশে যাচাই করুন (run_backtest দেখায়)।
"""
import copy
import itertools
import random
import numpy as np

from settings import CONFIG
from backtest.engine import run_simple, run_walk_forward
from utils.logger import get_logger

log = get_logger("optimizer")


# ---- কোন parameter কোন রেঞ্জে খুঁজব (সহজে বাড়ানো-কমানো যায়) ----
DEFAULT_SPACE = {
    "alpha.ema_fast":        [8, 10, 12, 14, 18],
    "alpha.ema_slow":        [21, 26, 34, 50, 60],
    "alpha.rsi_period":      [9, 14, 21],
    "alpha.signal_threshold": [0.08, 0.10, 0.12, 0.15, 0.20],  # trade frequency
    "alpha.w_trend":         [0.2, 0.3, 0.4, 0.5],
    "alpha.w_reversion":     [0.1, 0.15, 0.2, 0.3],
    "alpha.w_ml":            [0.15, 0.20, 0.30],
    "alpha.w_rl":            [0.0, 0.10, 0.20],          # RL (DQN) ওজন
    "alpha.w_ppo":           [0.0, 0.12, 0.20],          # PPO ওজন
    "risk.atr_sl_mult":      [1.0, 1.5, 2.0, 2.5],
    "risk.atr_tp_mult":      [2.0, 2.5, 3.0, 4.0],
}
# এই grid-এ মোট combination ≈ 5*5*3*5*4*4*3*4*4 = 288,000 (random search দরকার)


def _set_param(path: str, value):
    """'alpha.ema_fast' এর মতো path দিয়ে CONFIG-এ মান বসায়।"""
    section, key = path.split(".")
    setattr(getattr(CONFIG, section), key, value)


def _snapshot():
    """বর্তমান optimizable মানগুলো সংরক্ষণ করি (পরে ফেরত দিতে)।"""
    snap = {}
    for path in DEFAULT_SPACE:
        section, key = path.split(".")
        snap[path] = getattr(getattr(CONFIG, section), key)
    return snap


def _restore(snap):
    for path, val in snap.items():
        _set_param(path, val)


def _candidates(space, mode, n_random, seed):
    keys = list(space.keys())
    if mode == "grid":
        for combo in itertools.product(*[space[k] for k in keys]):
            yield dict(zip(keys, combo))
    else:  # random
        rng = random.Random(seed)
        seen = set()
        tries = 0
        while len(seen) < n_random and tries < n_random * 20:
            combo = tuple(rng.choice(space[k]) for k in keys)
            tries += 1
            if combo in seen:
                continue
            seen.add(combo)
            yield dict(zip(keys, combo))


def _objective(wf_stats, simple_stats, penalty=1.0):
    """overfit-শাস্তিসহ score। বড় = ভালো।"""
    wf_sh = wf_stats["sharpe"]
    is_sh = simple_stats["sharpe"]
    gap_pen = penalty * max(0.0, is_sh - wf_sh)
    dsr = wf_stats["deflated_sharpe_prob"]
    # খুব কম trade => অবিশ্বাস্য; সামান্য penalty
    trade_pen = 0.0 if wf_stats["num_trades"] >= 30 else 0.5
    return wf_sh + 0.5 * dsr - gap_pen - trade_pen


def optimize(df, mode="random", n_random=40, space=None,
             penalty=1.0, seed=7, top_k=5):
    """
    df: candle DataFrame (আসল data দিন!)
    return: best parameter dict + leaderboard
    """
    space = space or DEFAULT_SPACE
    snap = _snapshot()
    results = []

    cand_list = list(_candidates(space, mode, n_random, seed))
    total = len(cand_list)
    log.info(f"🔧 Optimization শুরু | mode={mode} | candidates={total}")

    try:
        for i, params in enumerate(cand_list, 1):
            # constraint: fast < slow নাহলে skip
            if params.get("alpha.ema_fast", 0) >= params.get("alpha.ema_slow", 1):
                continue
            # tp > sl নাহলে skip (R:R < 1 অর্থহীন)
            if params.get("risk.atr_tp_mult", 9) <= params.get("risk.atr_sl_mult", 0):
                continue

            for path, val in params.items():
                _set_param(path, val)

            try:
                wf = run_walk_forward(df)
                simple = run_simple(df)
            except Exception as e:
                log.warning(f"candidate {i} ব্যর্থ: {e}")
                continue

            score = _objective(wf["stats"], simple["stats"], penalty)
            results.append({
                "params": params,
                "score": score,
                "wf_sharpe": wf["stats"]["sharpe"],
                "wf_return": wf["stats"]["total_return"],
                "wf_maxdd": wf["stats"]["max_drawdown"],
                "wf_winrate": wf["stats"]["win_rate"],
                "wf_trades": wf["stats"]["num_trades"],
                "dsr": wf["stats"]["deflated_sharpe_prob"],
                "is_sharpe": simple["stats"]["sharpe"],
            })
            if i % 5 == 0 or i == total:
                best_so_far = max(results, key=lambda r: r["score"])["score"] if results else 0
                log.info(f"  [{i}/{total}] best score so far: {best_so_far:.2f}")
    finally:
        _restore(snap)   # CONFIG আগের অবস্থায় ফেরত

    if not results:
        log.warning("কোনো valid candidate পাওয়া যায়নি।")
        return None, []

    results.sort(key=lambda r: r["score"], reverse=True)
    best = results[0]
    log.info(f"✅ সেরা score={best['score']:.2f} | "
             f"WF Sharpe={best['wf_sharpe']:.2f} | "
             f"WF Return={best['wf_return']*100:.1f}% | "
             f"DSR={best['dsr']:.2f}")
    return best, results[:top_k]
