"""
BACKTEST RUNNER
===============
পুরো validation pipeline চালায় (research সূত্র অনুসরণে):
  1) Simple backtest (in-sample অনুভূতি)
  2) Walk-forward (overfitting-প্রতিরোধী, gold standard)
  3) Monte Carlo (ভাগ্য বনাম দক্ষতা, worst-case drawdown)
  4) সব metric ছাপায়: Sharpe, Sortino, MaxDD, Win-rate, Deflated Sharpe

চালাতে:  python run_backtest.py
"""
import warnings
warnings.filterwarnings("ignore")

from settings import CONFIG
from data.feed import get_bars
from backtest.engine import run_simple, run_walk_forward, monte_carlo
from backtest import report
from utils.logger import get_logger

log = get_logger("runner")


def pct(x): return f"{x*100:,.2f}%"


def print_stats(title, s):
    print(f"\n──────── {title} ────────")
    print(f"  Total Return     : {pct(s['total_return'])}")
    print(f"  Sharpe Ratio     : {s['sharpe']:.2f}")
    print(f"  Sortino Ratio    : {s['sortino']:.2f}")
    print(f"  Max Drawdown     : {pct(s['max_drawdown'])}")
    print(f"  Win Rate         : {pct(s['win_rate'])}")
    print(f"  Profit Factor    : {s['profit_factor']:.2f}")
    print(f"  Num Trades       : {s['num_trades']}")
    print(f"  Deflated Sharpe P: {s['deflated_sharpe_prob']:.2f}  "
          f"(1=বিশ্বাস্য, 0=সম্ভবত overfit)")


def main():
    print("=" * 62)
    print("   🧪 HEDGE-FUND BACKTEST & VALIDATION PIPELINE")
    print("=" * 62)
    # best_params.json থাকলে optimized parameter লোড করি
    try:
        from run_optimize import apply_best_params
        apply_best_params()
    except Exception:
        pass

    df = get_bars(for_backtest=True)
    log.info(f"Data: {len(df)} bars | {df['time'].iloc[0]} → {df['time'].iloc[-1]}")

    # ---- 1) simple ----
    simple = run_simple(df)
    print_stats("1) SIMPLE BACKTEST (in-sample)", simple["stats"])

    # ---- 2) walk-forward ----
    wf = run_walk_forward(df)
    print_stats(f"2) WALK-FORWARD ({wf['folds']} folds, out-of-sample)",
                wf["stats"])

    # ---- 3) Monte Carlo on walk-forward trades ----
    mc = monte_carlo(wf["trade_pnls"], CONFIG.backtest.initial_capital,
                     CONFIG.backtest.mc_runs)
    if mc:
        print(f"\n──────── 3) MONTE CARLO ({CONFIG.backtest.mc_runs} runs) ────────")
        print(f"  Median final     : ${mc['median_final']:,.0f}")
        print(f"  5th percentile   : ${mc['p5_final']:,.0f}")
        print(f"  95th percentile  : ${mc['p95_final']:,.0f}")
        print(f"  Worst drawdown   : {pct(mc['worst_drawdown'])}")
        print(f"  Prob. profitable : {pct(mc['prob_profit'])}")

    # ---- verdict ----
    print("\n" + "=" * 62)
    s = wf["stats"]
    ok = (s["sharpe"] > 0.5 and s["deflated_sharpe_prob"] > 0.5
          and s["max_drawdown"] > -0.25)
    print("   রায়:", "✅ আশাব্যঞ্জক — paper trade-এ পরীক্ষা করুন"
          if ok else "⚠️ দুর্বল — strategy/parameter উন্নত করতে হবে")
    print("   (মনে রাখবেন: ভালো backtest = ভবিষ্যৎ লাভের নিশ্চয়তা নয়)")
    print("=" * 62)

    # ---- HTML রিপোর্ট বানাই (ব্রাউজারে খুলে দেখুন) ----
    try:
        path = report.generate(
            wf, "Walk-Forward Backtest (Out-of-Sample)",
            "report.html", mc=mc, folds=wf.get("fold_summary"),
            extra_note="এই রিপোর্ট walk-forward (out-of-sample) ফলাফলের — "
                       "এটাই বাস্তবের সবচেয়ে কাছাকাছি।")
        print(f"\n📊 ভিজুয়াল রিপোর্ট তৈরি: {path}  (ব্রাউজারে খুলুন)")
    except Exception as e:
        log.warning(f"রিপোর্ট বানানো যায়নি: {e}")


if __name__ == "__main__":
    main()
