"""
🩺 SYSTEM DOCTOR
================
আপনার মেশিনে সিস্টেম চালানোর জন্য সব ঠিক আছে কিনা পরীক্ষা করে এবং
কী করতে হবে তা পরিষ্কার বাংলায় বলে দেয়।

চালান:  python doctor.py
"""
import importlib
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from settings import CONFIG


GREEN, RED, YEL, DIM, END = "\033[92m", "\033[91m", "\033[93m", "\033[90m", "\033[0m"


def check(label, ok, fix=""):
    mark = f"{GREEN}✅{END}" if ok else f"{RED}❌{END}"
    line = f"  {mark} {label}"
    if not ok and fix:
        line += f"\n       {YEL}→ {fix}{END}"
    print(line)
    return ok


def has(mod):
    try:
        importlib.import_module(mod)
        return True
    except Exception:
        return False


def main():
    print("=" * 60)
    print("   🩺 HEDGE-FUND TRADING SYSTEM — DOCTOR")
    print("=" * 60)

    # ---- Python ----
    print("\n🐍 Python")
    pv = sys.version_info
    check(f"Python {pv.major}.{pv.minor}.{pv.micro}",
          pv >= (3, 9), "Python 3.9+ ইনস্টল করুন (python.org)")

    # ---- core ----
    print("\n📦 মূল library (অবশ্যই লাগবে)")
    core_ok = True
    for m in ("pandas", "numpy"):
        core_ok &= check(m, has(m), f"pip install {m}")

    # ---- ML ----
    print("\n🤖 ML alpha (থাকলে ভালো; না থাকলে fallback চলে)")
    check("scikit-learn", has("sklearn"), "pip install scikit-learn")
    check("xgboost", has("xgboost"), "pip install xgboost  (নাহলে sklearn GBM চলবে)")

    # ---- Deep ----
    print("\n🧠 Deep alpha (LSTM/Transformer — ঐচ্ছিক)")
    torch_ok = has("torch")
    check("PyTorch", torch_ok,
          "pip install torch  (নাহলে sklearn MLP fallback চলবে)")
    if CONFIG.alpha.use_deep and not torch_ok:
        print(f"       {DIM}use_deep=True কিন্তু torch নেই — MLP fallback চলবে।{END}")

    # ---- Sentiment ----
    print("\n📰 News sentiment (FinBERT — ঐচ্ছিক)")
    check("transformers", has("transformers"),
          "pip install transformers torch  (নাহলে keyword fallback চলবে)")

    # ---- Data sources ----
    print("\n🌐 Data উৎস (আসল data-র জন্য)")
    mt5_ok = has("MetaTrader5")
    yf_ok = has("yfinance")
    check("MetaTrader5 (broker আসল data)", mt5_ok,
          "Windows-এ: pip install MetaTrader5  +  MT5 terminal খুলে login")
    check("yfinance (ফ্রি আসল Gold)", yf_ok,
          "pip install yfinance  (internet লাগবে)")
    from data.feed import _REAL_CACHE
    check("আসল-data cache ফাইল", os.path.exists(_REAL_CACHE),
          "python data/download_history.py চালিয়ে বহু বছরের আসল data নামান")

    if not mt5_ok and not yf_ok and not os.path.exists(_REAL_CACHE):
        print(f"\n  {RED}⚠️ এখন কোনো আসল data উৎস নেই — সিস্টেম চলবে না।{END}")
        print(f"  {YEL}   অন্তত একটা ঠিক করুন: MT5 খুলুন অথবা yfinance ইনস্টল করুন।{END}")

    # ---- Notify ----
    print("\n📱 Telegram alert (ঐচ্ছিক)")
    n = CONFIG.notify
    token_ok = n.enabled and bool(n.token)
    check("Telegram token", token_ok,
          "settings.py-তে notify.token দিন")
    if token_ok:
        try:
            from utils.notifier import auto_detect_chat_id
            cid = auto_detect_chat_id()
            check(f"chat_id {'('+cid+')' if cid else ''}", bool(cid),
                  "Telegram-এ আপনার bot-কে একটা message ('hi') পাঠান, তারপর আবার চালান")
        except Exception:
            check("chat_id", False, "bot-এ 'hi' পাঠান")

    # ---- Config sanity ----
    print("\n⚙️ Config পরীক্ষা")
    check(f"dry_run = {CONFIG.exec.dry_run}",
          True,
          "" if CONFIG.exec.dry_run else "সাবধান: আসল order যাবে!")
    if not CONFIG.exec.dry_run:
        print(f"       {RED}🔴 LIVE মোড চালু — আসল trade হবে! আগে Demo-তে test করুন।{END}")
    check(f"risk_per_trade = {CONFIG.risk.risk_per_trade*100:.2f}%",
          CONFIG.risk.risk_per_trade <= 0.02,
          "1-2% এর বেশি রিস্ক বিপজ্জনক — কমান")
    check(f"history_years = {CONFIG.data.history_years} (training data)",
          CONFIG.data.history_years >= 3,
          "বেশি বছরের data = ML/RL আরও ভালো শেখে")

    # ---- live data status ----
    print("\n📡 এখনকার data status")
    from data.feed import data_source_status
    print(f"  {DIM}{data_source_status()}{END}")

    # ---- verdict ----
    print("\n" + "=" * 60)
    if core_ok:
        print(f"  {GREEN}✅ মূল সিস্টেম চলবে।{END} backtest: python run_backtest.py")
        if mt5_ok or yf_ok or os.path.exists(_REAL_CACHE):
            print(f"  {GREEN}✅ আসল data পাওয়া যাবে।{END}")
        else:
            print(f"  {YEL}⚠️ এখন শুধু নকল data — আসল data উৎস যোগ করুন।{END}")
    else:
        print(f"  {RED}❌ আগে মূল library ইনস্টল করুন: pip install -r requirements.txt{END}")
    print("=" * 60)


if __name__ == "__main__":
    main()
