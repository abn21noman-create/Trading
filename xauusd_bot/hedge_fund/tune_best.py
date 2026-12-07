"""
🏆 BEST-CONFIG FINDER
=====================
কয়েকটা আলাদা কনফিগারেশন (filter on/off সমন্বয়) walk-forward-এ তুলনা করে
সবচেয়ে ভালোটা খুঁজে বের করে — "more features ≠ better" নীতি মেনে।
প্রতিটা config-এ ছোট optimization চালিয়ে best WF Sharpe দেখে সিদ্ধান্ত নেয়।

চালাতে:  python tune_best.py
ফল: best config + parameter `best_config.json` ও `best_params.json`-এ সেভ।
"""
import json
import warnings
warnings.filterwarnings("ignore")

from settings import CONFIG
from data.feed import get_bars
from backtest.optimizer import optimize
from backtest.engine import run_walk_forward
from utils.logger import get_logger

log = get_logger("tune")


# পরীক্ষা করার কনফিগ-প্রোফাইল (filter সমন্বয়)
PROFILES = {
    "lean (core alpha only)": {
        "alpha.use_deep": False, "alpha.use_rl": False, "alpha.use_ppo": False,
        "alpha.use_ensemble": False, "mtf.enabled": False, "corr.enabled": False,
        "sentiment.enabled": False,
    },
    "core + MTF": {
        "alpha.use_deep": False, "alpha.use_rl": False, "alpha.use_ppo": False,
        "alpha.use_ensemble": False, "mtf.enabled": True, "corr.enabled": False,
        "sentiment.enabled": False,
    },
    "ML + RL + PPO": {
        "alpha.use_deep": False, "alpha.use_rl": True, "alpha.use_ppo": True,
        "alpha.use_ensemble": False, "mtf.enabled": True, "corr.enabled": False,
        "sentiment.enabled": False,
    },
    "full + ensemble": {
        "alpha.use_deep": False, "alpha.use_rl": True, "alpha.use_ppo": True,
        "alpha.use_ensemble": True, "mtf.enabled": True, "corr.enabled": False,
        "sentiment.enabled": False,
    },
}


def _set(path, val):
    sec, key = path.split(".")
    setattr(getattr(CONFIG, sec), key, val)


def main():
    print("=" * 64)
    print("   🏆 BEST-CONFIG FINDER (walk-forward তুলনা)")
    print("=" * 64)
    df = get_bars(for_backtest=True)
    log.info(f"Data: {len(df)} bars")

    results = []
    for name, profile in PROFILES.items():
        for p, v in profile.items():
            _set(p, v)
        log.info(f"\n🔬 Profile: {name}")
        try:
            best, _ = optimize(df, mode="random", n_random=18, penalty=1.0)
        except Exception as e:
            log.warning(f"  skip ({e})")
            continue
        if not best:
            continue
        results.append((name, best))
        log.info(f"  → WF Sharpe={best['wf_sharpe']:.2f} | "
                 f"Return={best['wf_return']*100:.1f}% | "
                 f"DD={best['wf_maxdd']*100:.1f}% | DSR={best['dsr']:.2f} | "
                 f"trades={best['wf_trades']}")

    if not results:
        log.error("কোনো ফল পাওয়া যায়নি।")
        return

    # সেরা: DSR>0.5 এবং সর্বোচ্চ (WF Sharpe − drawdown penalty)
    def score(b):
        s = b["wf_sharpe"] + 0.5 * b["dsr"] + b["wf_maxdd"]  # maxdd ঋণাত্মক
        return s
    results.sort(key=lambda r: score(r[1]), reverse=True)

    print("\n──────── 🏆 PROFILE LEADERBOARD ────────")
    print(f"{'Profile':<24}{'WF_Sharpe':>10}{'Return':>9}{'MaxDD':>8}"
          f"{'DSR':>6}{'Trades':>8}")
    for name, b in results:
        print(f"{name:<24}{b['wf_sharpe']:>10.2f}{b['wf_return']*100:>8.1f}%"
              f"{b['wf_maxdd']*100:>7.1f}%{b['dsr']:>6.2f}{b['wf_trades']:>8}")

    best_name, best = results[0]
    print(f"\n✅ সেরা profile: {best_name}")

    # best profile-এর filter সেটিং + best parameter সেভ
    chosen = {**PROFILES[best_name], **best["params"]}
    with open("best_params.json", "w", encoding="utf-8") as f:
        json.dump({"best": chosen, "metrics": {
            "profile": best_name, "wf_sharpe": best["wf_sharpe"],
            "wf_return": best["wf_return"], "wf_maxdd": best["wf_maxdd"],
            "dsr": best["dsr"]}}, f, indent=2)
    print(f"💾 best_params.json সেভ হলো (profile + parameter)।")
    print("👉 এখন: python run_backtest.py  (auto এই best config ব্যবহার করবে)")


if __name__ == "__main__":
    main()
