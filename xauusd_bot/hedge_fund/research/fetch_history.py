"""
লম্বা ইতিহাস ডাউনলোড (গবেষণার জন্য, bot চালাতে লাগে না)
==========================================================
উৎস: GitHub repo ejtraderLabs/historical-data (MetaTrader export, ২০১২–২০২২,
১২টা market: XAUUSD + ১১টা FX pair)। H1 ফাইল মোট ~৪৫ MB।
ফাইল যায় data/long/ ফোল্ডারে (.gitignore-এ আছে, GitHub-এ commit হয় না)।

সময়: MT5 broker time = New York + 7 ঘণ্টা (GMT+2/+3, US DST মেনে)। gold-এর
সবচেয়ে বড় ঘণ্টা (US data 08:30 ET) broker 15:00 bar-এ পড়ে, শীত/গ্রীষ্ম দুটোতেই
— এতে নিশ্চিত হওয়া গেছে। load_long() UTC-তে রূপান্তর করে দেয়।
দাম "point"-এ রাখা (XAU ×100, FX ×100000, JPY ×1000) — load_long() ভাগ করে দেয়।

চালানো:  python research/fetch_history.py      (gh CLI অথবা internet লাগবে)
"""
from __future__ import annotations

import os
import subprocess
import sys
import urllib.request

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(os.path.dirname(HERE), "data", "long")
REPO = "ejtraderLabs/historical-data"
SYMBOLS = ("XAUUSD", "EURUSD", "GBPUSD", "USDJPY", "AUDUSD", "USDCAD", "USDCHF",
           "EURJPY", "GBPJPY", "AUDJPY", "EURGBP", "EURCHF")
SCALE = {"XAUUSD": 100.0}            # বাকি: JPY-pair 1000, অন্য FX 100000


def _scale(sym: str) -> float:
    if sym in SCALE:
        return SCALE[sym]
    return 1000.0 if sym.endswith("JPY") else 100000.0


def download(tf: str = "h1") -> None:
    os.makedirs(OUT, exist_ok=True)
    for s in SYMBOLS:
        dst = os.path.join(OUT, f"{s}{tf}.csv")
        if os.path.exists(dst) and os.path.getsize(dst) > 1000:
            print(f"✓ {s} আগে থেকেই আছে")
            continue
        path = f"{s}/{s}{tf}.csv"
        try:   # gh CLI (auth থাকলে rate-limit কম)
            data = subprocess.run(
                ["gh", "api", "-H", "Accept: application/vnd.github.raw",
                 f"repos/{REPO}/contents/{path}"], capture_output=True, check=True).stdout
        except Exception:
            url = f"https://raw.githubusercontent.com/{REPO}/master/{path}"
            data = urllib.request.urlopen(url, timeout=120).read()
        with open(dst, "wb") as f:
            f.write(data)
        print(f"⬇️ {s}: {len(data)/1e6:.1f} MB")


def load_long(sym: str, tf: str = "h1") -> pd.DataFrame:
    d = pd.read_csv(os.path.join(OUT, f"{sym}{tf}.csv"))
    t = pd.to_datetime(d["Date"]) - pd.Timedelta(hours=7)          # broker → New York
    t = t.dt.tz_localize("America/New_York", ambiguous="NaT", nonexistent="NaT")
    k = _scale(sym)
    out = pd.DataFrame({"time": t.dt.tz_convert("UTC"),
                        "open": d["open"] / k, "high": d["high"] / k,
                        "low": d["low"] / k, "close": d["close"] / k})
    return out.dropna().reset_index(drop=True)


if __name__ == "__main__":
    download(sys.argv[1] if len(sys.argv) > 1 else "h1")
