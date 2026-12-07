"""
🚀 ONE-CLICK LAUNCHER (v2)
==========================
    python start.py              চেক + bot (watchdog সহ)
    python start.py --research   আগে সৎ backtest (walk-forward + holdout) দেখাবে

ক্রম:
  1. doctor — library / MT5 / .env চেক
  2. Telegram — শুধু .env-এর TELEGRAM_CHAT_ID (auto-detect নিরাপত্তার কারণে বাদ)
  3. (ঐচ্ছিক) run_v2_research.py — সৎ যাচাই
  4. watchdog.py → bot.py (একমাত্র entry point; demo-only; ডিফল্ট DRY_RUN)
"""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from settings import CONFIG  # noqa: E402
from utils.logger import get_logger  # noqa: E402

log = get_logger("start")


def step(n, text):
    print(f"\n\033[96m━━━ ধাপ {n}: {text} ━━━\033[0m")


def main():
    print("=" * 62)
    print("   🚀 TRADING BOT v2 — LAUNCHER")
    print("   ⚠️ লাভের কোনো নিশ্চয়তা নেই। শুধু DEMO account।")
    print("=" * 62)

    step(1, "সিস্টেম চেক (doctor)")
    try:
        import doctor
        doctor.main()
    except SystemExit:
        pass
    except Exception as e:
        log.warning(f"doctor চালাতে সমস্যা: {e}")

    step(2, "Telegram")
    n = CONFIG.notify
    if n.token and n.chat_id:
        from utils.notifier import send
        ok = send(f"🚀 Bot v2 চালু হচ্ছে | "
                  f"{'🧪 DRY_RUN' if CONFIG.exec.dry_run else '🟢 DEMO orders'}")
        print("  ✅ test message পাঠানো হলো।" if ok else "  ⚠️ পাঠানো যায়নি — token/chat_id দেখুন।")
    else:
        print("  ℹ️ Telegram বন্ধ। চালু করতে .env-এ TELEGRAM_BOT_TOKEN ও TELEGRAM_CHAT_ID দিন")
        print("     (নিজের chat_id জানতে Telegram-এ @userinfobot-কে message দিন)।")

    if "--research" in sys.argv:
        step(3, "সৎ backtest (walk-forward + holdout + দ্বিগুণ খরচ)")
        subprocess.run([sys.executable, "run_v2_research.py"], cwd=HERE)

    step(4, "Bot চালু (watchdog সহ)")
    print(f"  Mode: {'🧪 DRY_RUN (paper)' if CONFIG.exec.dry_run else '🟢 DEMO orders'} | "
          f"Symbols: {', '.join(CONFIG.bot.symbols)} | risk {CONFIG.bot.risk_frac:.2%}/trade")
    try:
        subprocess.run([sys.executable, "watchdog.py"], cwd=HERE)
    except KeyboardInterrupt:
        print("\n⏹️ থামানো হলো।")


if __name__ == "__main__":
    main()
