"""
🛡️ WATCHDOG — Auto-Restart Supervisor
=====================================
bot crash করলে (exception, network drop, MT5 disconnect) নিজে থেকে আবার
চালু করে — যাতে 24/7 চলতে পারে। exponential backoff সহ (বারবার দ্রুত
restart করে CPU/broker-কে অত্যাচার করে না)।

চালাতে:  python watchdog.py
বন্ধ করতে: Ctrl+C (watchdog ও child দুটোই থামে)

এটা bot.py-কে একটা আলাদা process হিসেবে চালায় ও নজর রাখে।
"""
import subprocess
import sys
import time
import os
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
TARGET = os.path.join(HERE, "bot.py")   # একমাত্র entry point (v2)

MAX_BACKOFF = 300          # সর্বোচ্চ ৫ মিনিট অপেক্ষা
BASE_BACKOFF = 5           # শুরুতে ৫ সেকেন্ড
RESET_AFTER = 600          # ১০ মিনিট স্থিরভাবে চললে backoff রিসেট


def log(msg):
    print(f"[WATCHDOG {datetime.now().strftime('%H:%M:%S')}] {msg}", flush=True)


def try_notify(text):
    """Telegram alert (থাকলে)। watchdog নিজেও জানায়।"""
    try:
        sys.path.insert(0, HERE)
        from utils.notifier import send
        send(text)
    except Exception:
        pass


def main():
    log("🛡️ Watchdog শুরু — bot.py নজরে রাখছি।")
    try_notify("🛡️ <b>Watchdog চালু</b> — bot 24/7 নজরে।")
    backoff = BASE_BACKOFF
    restarts = 0

    try:
        while True:
            start = time.time()
            log(f"▶️ bot.py চালু হচ্ছে (restart #{restarts})...")
            try:
                proc = subprocess.run([sys.executable, TARGET], cwd=HERE)
                code = proc.returncode
            except KeyboardInterrupt:
                raise
            except Exception as e:
                log(f"child চালাতে সমস্যা: {e}")
                code = -1

            ran_for = time.time() - start

            if code == 3:
                log("🛑 bot fatal কারণে থেমেছে (demo নয় / আরেকটা bot চলছে / config ভুল) — restart নয়।")
                try_notify("🛑 <b>Bot থেমেছে</b> (fatal) — লগ দেখুন। auto-restart হবে না।")
                break
            if code == 0:
                log("✅ bot স্বাভাবিকভাবে থেমেছে (exit 0)। watchdog বন্ধ।")
                break

            # অনেকক্ষণ চলেছিল => backoff রিসেট
            if ran_for > RESET_AFTER:
                backoff = BASE_BACKOFF

            restarts += 1
            log(f"⚠️ bot থেমে গেছে (exit={code}, চলেছিল {ran_for:.0f}s)। "
                f"{backoff}s পর restart...")
            try_notify(f"⚠️ <b>Bot crash</b> (exit {code})\n"
                       f"{backoff}s পর auto-restart (#{restarts})।")
            time.sleep(backoff)
            backoff = min(MAX_BACKOFF, backoff * 2)   # exponential backoff

    except KeyboardInterrupt:
        log("⏹️ Watchdog বন্ধ (Ctrl+C)।")
        try_notify("⏹️ <b>Watchdog বন্ধ</b> করা হলো।")


if __name__ == "__main__":
    main()
