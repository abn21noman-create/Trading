"""
⭐ RUN ALL — একটা command-এ পুরো সিস্টেম
========================================
    python run_all.py

যা চালু করে (একসাথে):
  1. 🚀 Bot v2 (bot.py) (background) — selected pair trade করে
  2. 📊 Web dashboard — http://localhost:8080 (pair select + analysis)

dashboard-এ checkbox দিয়ে যেসব pair বাছবেন সেগুলোই trade হবে।
profit-এ অটো close, সব risk management চালু। বন্ধ করতে Ctrl+C।

নিরাপত্তা: settings.exec.dry_run=True হলে paper mode (আসল order নয়)।
"""
import os
import sys
import time
import subprocess
import threading

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from settings import CONFIG
from utils.logger import get_logger

log = get_logger("run-all")


def main():
    print("=" * 62)
    print("   ⭐ GOLD AI SYSTEM — ALL IN ONE")
    print("   Mode:", "DRY_RUN (paper)" if CONFIG.exec.dry_run else "LIVE")
    print("=" * 62)

    # best_params + history data নিশ্চিত (start.py-এর মতো হালকা প্রস্তুতি)
    hist = os.path.join(HERE, "data", "XAUUSD_history.csv")
    if not os.path.exists(hist):
        print("⏳ প্রথমবার: বহু বছরের আসল data নামাচ্ছি...")
        try:
            subprocess.run([sys.executable, "data/download_history.py"],
                           cwd=HERE, timeout=180)
        except Exception:
            pass

    # engine ও dashboard আলাদা process-এ চালাই
    print("\nTrading engine starting...")
    engine = subprocess.Popen([sys.executable, "bot.py"], cwd=HERE)
    time.sleep(2)
    print("Web dashboard starting...")
    dash = subprocess.Popen([sys.executable, "web_dashboard.py"], cwd=HERE)

    print("\n" + "=" * 62)
    print("   All services started!")
    print("   Dashboard:  http://localhost:8080")
    print("   Select pairs in the dashboard to trade them")
    print("   Stop with Ctrl+C")
    print("=" * 62)

    try:
        # যেকোনো একটা মরে গেলে অন্যটাও থামাই
        while True:
            code = engine.poll() if engine is not None else None
            if code == 3:
                log.error("bot fatal কারণে থেমেছে (demo নয়/আরেকটা bot চলছে) — restart নয়।")
                engine = None
            elif code is not None:
                log.warning("bot থেমে গেছে — restart হচ্ছে...")
                engine = subprocess.Popen([sys.executable, "bot.py"], cwd=HERE)
            if dash.poll() is not None:
                log.warning("dashboard থেমে গেছে — restart হচ্ছে...")
                dash = subprocess.Popen([sys.executable, "web_dashboard.py"], cwd=HERE)
            time.sleep(5)
    except KeyboardInterrupt:
        print("\nShutting down...")
        for p in (engine, dash):
            if p is None:
                continue
            try:
                p.terminate()
            except Exception:
                pass


if __name__ == "__main__":
    main()
