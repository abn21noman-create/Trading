"""
🔧 OPTIMIZER RUNNER
===================
আসল data-তে walk-forward optimization চালিয়ে সেরা parameter খোঁজে,
ফলাফল `best_params.json`-এ সেভ করে, আর একটা leaderboard ছাপে।

চালাতে:  python run_optimize.py

সেরা parameter ব্যবহার করতে: `best_params.json` খুলে settings.py-তে বসান,
অথবা apply_best_params() নিজে থেকে লোড করতে পারে (নিচে দেখুন)।
"""
import sys
import json
import warnings
warnings.filterwarnings("ignore")

from settings import CONFIG
from data.feed import get_bars
from backtest.optimizer import optimize
from utils.logger import get_logger

log = get_logger("opt-run")

OUT = "best_params.json"


def main():
    print("=" * 64)
    print("   🔧 WALK-FORWARD PARAMETER OPTIMIZER (overfit-aware)")
    print("=" * 64)

    # --big => 150 candidate (বড় খোঁজ), নাহলে 40
    big = "--big" in sys.argv
    n = 150 if big else 40
    for a in sys.argv:
        if a.startswith("--n="):
            try:
                n = int(a.split("=")[1])
            except ValueError:
                pass

    df = get_bars(for_backtest=True)
    log.info(f"Data: {len(df)} bars | {df['time'].iloc[0]} → {df['time'].iloc[-1]}")
    log.info(f"🔧 {n} candidate পরীক্ষা হবে "
             f"({'বড় খোঁজ' if big else 'দ্রুত খোঁজ; --big দিলে 150'})")
    if len(df) < 1500:
        log.warning("⚠️ data কম — ফল অবিশ্বস্ত হতে পারে। বেশি history নিন।")

    best, leaderboard = optimize(df, mode="random", n_random=n, penalty=1.0)

    if not best:
        print("কোনো ভালো parameter পাওয়া যায়নি।")
        return

    # ---- leaderboard ----
    print("\n──────── 🏆 TOP PARAMETERS (walk-forward) ────────")
    print(f"{'#':<3}{'Score':>7}{'WF_Sharpe':>11}{'WF_Ret':>9}"
          f"{'MaxDD':>9}{'Win':>7}{'Trades':>8}{'DSR':>6}")
    for i, r in enumerate(leaderboard, 1):
        print(f"{i:<3}{r['score']:>7.2f}{r['wf_sharpe']:>11.2f}"
              f"{r['wf_return']*100:>8.1f}%{r['wf_maxdd']*100:>8.1f}%"
              f"{r['wf_winrate']*100:>6.0f}%{r['wf_trades']:>8}{r['dsr']:>6.2f}")

    # ---- best params সেভ ----
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump({"best": best["params"], "metrics": {
            "score": best["score"], "wf_sharpe": best["wf_sharpe"],
            "wf_return": best["wf_return"], "wf_maxdd": best["wf_maxdd"],
            "dsr": best["dsr"]}}, f, indent=2)
    print(f"\n💾 সেরা parameter সেভ হলো: {OUT}")

    print("\n──────── সেরা parameter ────────")
    for k, v in best["params"].items():
        print(f"  {k} = {v}")

    # ---- verdict ----
    print("\n" + "=" * 64)
    if best["wf_sharpe"] > 0.5 and best["dsr"] > 0.5:
        print("  ✅ আশাব্যঞ্জক parameter পাওয়া গেছে — paper trade-এ পরীক্ষা করুন।")
    elif best["wf_sharpe"] > 0:
        print("  🟡 কিছুটা ভালো, কিন্তু আরও কাজ দরকার (feature/strategy যোগ করুন)।")
    else:
        print("  ⚠️ এই data/strategy-তে এখনো লাভজনক parameter নেই।")
        print("     এটা সততা — curve-fit করে মিথ্যা ভালো দেখানোর চেয়ে ভালো।")
    print("  (মনে রাখবেন: optimization-ও overfit করতে পারে — validation জরুরি)")
    print("=" * 64)


def apply_best_params():
    """best_params.json থাকলে CONFIG-এ বসায় (live_trade/run_backtest শুরুতে ডাকা যায়)।"""
    import os
    if not os.path.exists(OUT):
        return False
    try:
        with open(OUT, encoding="utf-8") as f:
            data = json.load(f)
        for path, val in data["best"].items():
            section, key = path.split(".")
            setattr(getattr(CONFIG, section), key, val)
        log.info(f"✅ best_params.json থেকে parameter লোড হলো।")
        return True
    except Exception as e:
        log.warning(f"best_params লোড ব্যর্থ: {e}")
        return False


if __name__ == "__main__":
    main()
