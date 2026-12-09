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

দ্বিতীয় উৎস (download_extra): TheSnowGuru/... (Dukascopy-ধাঁচ, UTC) — gold ২০০৭–২০২৩,
silver, Brent, US30/USTEC/US500/DAX, BTC/ETH; এবং ২০২৫-এর gold H1।

চালানো:  python research/fetch_history.py      (gh CLI অথবা internet লাগবে; মোট ~৮০ MB)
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


# ── দ্বিতীয়, স্বাধীন উৎস (Dukascopy-ধাঁচের export, সময় UTC — gold-এর সবচেয়ে বড় ঘণ্টা
#    শীতে 13, গ্রীষ্মে 12 UTC = US data 08:30 ET, তাই যাচাই করা) ──
REPO2 = "TheSnowGuru/Stocks-Futures-Financial-Time-series-Tick-Bar-Data"
SOURCE2 = {   # আমাদের নাম: repo-র path
    "XAUUSD": "commodities/gold/XAUUSD_H1.csv",          # ২০০৭–২০২৩
    "XAGUSD": "commodities/silver/XAGUSD_H1.csv",        # ২০১১–২০২৩
    "UKOIL": "commodities/brent/BRENTCMDUSD_H1.csv",     # ২০১৩–২০২৩
    "US30": "indices/dow30/USA30IDXUSD_H1.csv",
    "USTEC": "indices/nasdaq100/USATECHIDXUSD_H1.csv",
    "US500": "indices/s&p500/USA500IDXUSD_H1.csv",
    "DE30": "indices/dax30/DEUIDXEUR_H1.csv",
    "BTCUSD": "crypto/btcusd/BTCUSD_H1.csv",             # ২০১৭–২০২৩
    "ETHUSD": "crypto/ethusd/ETHUSD_H1.csv",
}
# ২০২৫ gold H1 (MT5 export, broker time = NY+7) — "একদম নতুন" যাচাইয়ের জন্য
GOLD_2025 = ("budimanlai/forex-tick", "data/XAUUSD_H1.csv")


def _gh_raw(repo: str, path: str) -> bytes:
    import urllib.parse
    try:
        return subprocess.run(
            ["gh", "api", "-H", "Accept: application/vnd.github.raw",
             f"repos/{repo}/contents/{urllib.parse.quote(path)}"],
            capture_output=True, check=True).stdout
    except Exception:
        url = f"https://raw.githubusercontent.com/{repo}/HEAD/{urllib.parse.quote(path)}"
        return urllib.request.urlopen(url, timeout=120).read()


def download_extra() -> None:
    os.makedirs(OUT, exist_ok=True)
    for name, path in SOURCE2.items():
        dst = os.path.join(OUT, f"{name}_src2_h1.csv")
        if not (os.path.exists(dst) and os.path.getsize(dst) > 1000):
            data = _gh_raw(REPO2, path)
            if data[:200].lstrip().startswith(b"version https://git-lfs"):
                print(f"✗ {name}: LFS pointer — বাদ"); continue
            d = pd.read_csv(__import__("io").BytesIO(data), sep="\t")
            out = pd.DataFrame({"time": pd.to_datetime(d["Time"]).dt.tz_localize("UTC"),
                                "open": d["Open"], "high": d["High"], "low": d["Low"],
                                "close": d["Close"]})
            out.to_csv(dst, index=False)
            print(f"⬇️ {name} (উৎস ২): {len(out)} bar")
    dst = os.path.join(OUT, "XAUUSD_2025_h1.csv")
    if not os.path.exists(dst):
        raw = _gh_raw(*GOLD_2025)
        b = pd.read_csv(__import__("io").BytesIO(raw), sep="\t")
        b.columns = [c.strip("<>").lower() for c in b.columns]
        t = pd.to_datetime(b["date"] + " " + b["time"], format="%Y.%m.%d %H:%M:%S")
        t = (t - pd.Timedelta(hours=7)).dt.tz_localize(
            "America/New_York", ambiguous="NaT", nonexistent="NaT").dt.tz_convert("UTC")
        o = pd.DataFrame({"time": t, "open": b["open"], "high": b["high"], "low": b["low"],
                          "close": b["close"]}).dropna()
        o.to_csv(dst, index=False)
        print(f"⬇️ XAUUSD 2025: {len(o)} bar")


def load_src2(name: str) -> pd.DataFrame:
    d = pd.read_csv(os.path.join(OUT, f"{name}_src2_h1.csv"))
    d["time"] = pd.to_datetime(d["time"], utc=True)
    return d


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
    download_extra()
