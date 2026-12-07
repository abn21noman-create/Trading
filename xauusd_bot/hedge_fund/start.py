"""
🚀 ONE-CLICK LAUNCHER  --  শুধু এটা চালান, সব হবে
================================================
    python start.py

যা করে (ক্রমে):
  1. doctor — সব ঠিক আছে কিনা সংক্ষিপ্ত চেক
  2. Telegram chat_id auto-detect (bot-এ "hi" পাঠালেই হবে)
  3. আসল data নিশ্চিত (MT5/yfinance/cache)
  4. best_params.json না থাকলে optimizer চালিয়ে সেরা parameter বের করে
  5. dashboard.html বানায় (ব্রাউজারে খুলুন)
  6. watchdog সহ live_trade চালু (auto-restart, 24/7)

নিরাপত্তা: settings.exec.dry_run = True থাকলে paper mode (আসল order নয়)।
চালু করার আগে Telegram-এ আপনার bot @goldarenanomanbot-কে "hi" পাঠান।
"""
import os
import sys
import subprocess

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
HERE = os.path.dirname(os.path.abspath(__file__))

from settings import CONFIG
from utils.logger import get_logger

log = get_logger("start")


def step(n, text):
    print(f"\n\033[96m━━━ ধাপ {n}: {text} ━━━\033[0m")


def main():
    print("=" * 62)
    print("   🚀 GOLD TRADING SYSTEM — ONE-CLICK LAUNCHER")
    print("=" * 62)

    # ---- ধাপ 1: doctor ----
    step(1, "সিস্টেম চেক (doctor)")
    try:
        import doctor
        doctor.main()
    except SystemExit:
        pass
    except Exception as e:
        log.warning(f"doctor চালাতে সমস্যা: {e}")

    # ---- ধাপ 2: Telegram chat_id ----
    step(2, "Telegram সংযোগ")
    try:
        from utils.notifier import auto_detect_chat_id, send
        cid = auto_detect_chat_id()
        if cid:
            send("🚀 <b>Gold Trading System চালু হচ্ছে</b>\n"
                 f"Account: {CONFIG.mt5.login} | {CONFIG.data.symbol}\n"
                 f"Mode: {'🧪 DRY_RUN' if CONFIG.exec.dry_run else '🔴 LIVE'}")
            print(f"  ✅ Telegram যুক্ত (chat_id: {cid}) — একটা test message পাঠানো হলো।")
        else:
            print("  ⚠️ chat_id পাওয়া যায়নি। Telegram-এ @goldarenanomanbot-কে")
            print("     একটা message ('hi') পাঠিয়ে আবার start.py চালান।")
    except Exception as e:
        log.warning(f"Telegram সমস্যা: {e}")

    # ---- ধাপ 3: আসল data (training-এর জন্য বহু বছরের) ----
    step(3, "আসল (live) data নিশ্চিত করা")
    import os as _os
    hist = _os.path.join(HERE, "data", "XAUUSD_history.csv")
    if not _os.path.exists(hist):
        print("  ⏳ বহু বছরের আসল data নামাচ্ছি (training accurate করতে)...")
        try:
            subprocess.run([sys.executable, "data/download_history.py"],
                           cwd=HERE, timeout=180)
        except Exception as _e:
            log.warning(f"history download skip: {_e}")
    try:
        from data.feed import get_bars, data_source_status
        df = get_bars(for_backtest=True)
        print(f"  ✅ আসল data: {len(df)} bars | "
              f"{df['time'].iloc[0]} → {df['time'].iloc[-1]}")
        print(f"  source: {data_source_status()}")
    except Exception as e:
        log.error(f"❌ আসল data আনতে ব্যর্থ: {e}")
        print("  → MT5 খুলে login করুন, অথবা: pip install yfinance")
        return

    # ---- ধাপ 3.5: news calendar ----
    step("3.5", "আসল news calendar ডাউনলোড")
    try:
        subprocess.run([sys.executable, "data/news_download.py"], cwd=HERE, timeout=60)
    except Exception as e:
        log.warning(f"news download skip: {e}")

    # ---- ধাপ 4: best parameter ----
    step(4, "সেরা parameter (optimizer)")
    bp = os.path.join(HERE, "best_params.json")
    if os.path.exists(bp):
        print("  ✅ best_params.json আছে — সেটাই ব্যবহার হবে।")
    else:
        print("  ⏳ best_params.json নেই — optimizer চালাচ্ছি (একটু সময় লাগবে)...")
        try:
            subprocess.run([sys.executable, "run_optimize.py"], cwd=HERE, timeout=900)
        except Exception as e:
            log.warning(f"optimizer skip: {e}")

    # ---- ধাপ 5: dashboard ----
    step(5, "Dashboard তৈরি")
    try:
        import dashboard
        path = dashboard.write_once()
        print(f"  ✅ {path} — ব্রাউজারে খুলুন (live দেখতে আলাদা terminal-এ:")
        print("     python dashboard.py --watch)")
    except Exception as e:
        log.warning(f"dashboard skip: {e}")

    # ---- ধাপ 6: live trading (watchdog) ----
    step(6, "Live trading চালু (watchdog সহ)")
    mode = "🧪 DRY_RUN (paper — আসল order নয়)" if CONFIG.exec.dry_run else "🔴 LIVE (আসল order!)"
    print(f"  Mode: {mode}")
    if not CONFIG.exec.dry_run:
        print("  \033[91m⚠️ LIVE মোড! ৫ সেকেন্ডের মধ্যে Ctrl+C চাপুন থামাতে।\033[0m")
        import time
        time.sleep(5)
    print("  ▶️ watchdog.py চালু হচ্ছে (Ctrl+C দিয়ে থামান)...\n")
    try:
        subprocess.run([sys.executable, "watchdog.py"], cwd=HERE)
    except KeyboardInterrupt:
        print("\n⏹️ থামানো হলো।")


if __name__ == "__main__":
    main()
