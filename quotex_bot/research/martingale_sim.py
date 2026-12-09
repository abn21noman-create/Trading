"""
মার্টিংগেল বনাম ফিক্সড স্টেক — Monte Carlo (cbtradersbd Quotex-API-র martingale.py: হারলে স্টেক ×2.2)।

অনুমান: win-rate 53.5% (আমাদের সেরা যাচাই-করা নিয়ম), payout 0.85 / 0.90, ব্যালান্স $100,
৬ মাস × দিনে ২০ ট্রেড = 2,400 ট্রেড, প্রতিটা পথ 10,000 বার।

চালাও: python research/martingale_sim.py
"""
import numpy as np


def simulate(winrate, payout, mode, n_paths=10_000, n_trades=2_400, bal0=100.0, base=1.0,
             mult=2.2, max_steps=7, seed=7):
    rng = np.random.default_rng(seed)
    wins = rng.random((n_paths, n_trades)) < winrate
    final = np.empty(n_paths)
    ruined = np.zeros(n_paths, bool)
    for p in range(n_paths):
        bal, stake, step = bal0, base, 0
        for w in wins[p]:
            if stake > bal:            # পরের স্টেক দেওয়ার টাকা নেই = কার্যত শেষ
                ruined[p] = True
                break
            if w:
                bal += stake * payout
                stake, step = base, 0
            else:
                bal -= stake
                if mode == "martingale":
                    step += 1
                    stake = base * mult ** step if step < max_steps else base
                    if step >= max_steps:
                        step = 0
        final[p] = bal
    return final, ruined


if __name__ == "__main__":
    print(f"{'payout':>6} {'mode':>10} {'মিডিয়ান শেষ $':>14} {'গড় শেষ $':>10} {'লাভে শেষ':>9} {'শেষ (ruin)':>10}")
    for payout in (0.85, 0.90):
        for mode in ("fixed", "martingale"):
            f, r = simulate(0.535, payout, mode, n_paths=4000)
            print(f"{payout:>6.2f} {mode:>10} {np.median(f):>14.1f} {f.mean():>10.1f} "
                  f"{(f > 100).mean():>9.1%} {r.mean():>10.1%}")
