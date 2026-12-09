"""
১-মিনিট (M1) আসল-মার্কেট ডাটা ডাউনলোড — Quotex-স্টাইল শর্ট-এক্সপায়ারি গবেষণার জন্য।

সোর্স: github.com/TheSnowGuru/Stocks-Futures-Financial-Time-series-Tick-Bar-Data
(প্রতিটা ফাইল ~200,000 M1 bar, 2023-02 → 2023-09; ট্যাব-সেপারেটেড)

⚠️ এটা "আসল" ইন্টারব্যাংক/এক্সচেঞ্জ দাম। Quotex-এর OTC দাম ব্রোকার নিজে বানায় —
তার পাবলিক ইতিহাস নেই, তাই OTC-র উপর কোনো backtest এখানে সম্ভব নয়।

চালাও:  python research/fetch_m1.py      (~110 MB, data/m1/ — gitignored)
"""
import os
import subprocess
import sys
import urllib.request

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(os.path.dirname(HERE), "data", "m1")
REPO = "TheSnowGuru/Stocks-Futures-Financial-Time-series-Tick-Bar-Data"
BRANCH = "main"

FILES = {
    "EURUSD": "forex/eurusd/EURUSD_M1.csv",
    "GBPUSD": "forex/gbpusd/GBPUSD_M1.csv",
    "USDJPY": "forex/usdjpy/USDJPY_M1.csv",
    "AUDUSD": "forex/audusd/AUDUSD_M1.csv",
    "USDCAD": "forex/usdcad/USDCAD_M1.csv",
    "EURJPY": "forex/eurjpy/EURJPY_M1.csv",
    "XAUUSD": "commodities/gold/XAUUSD_M1.csv",
    "XAGUSD": "commodities/silver/XAGUSD_M1.csv",
    "BTCUSD": "crypto/btcusd/BTCUSD_M1.csv",
    "ETHUSD": "crypto/ethusd/ETHUSD_M1.csv",
}


# সোর্স ২ (আলাদা ফিড, স্বাধীন যাচাইয়ের জন্য): github.com/budimanlai/forex-tick —
# MT5 export, XAUUSD M1 2021-01 → 2025-12 (৫ বছর, ~110 MB)। সময় = ব্রোকার সার্ভার টাইম।
GOLD_LONG_REPO = "budimanlai/forex-tick"
GOLD_LONG_FILES = [
    "XAUUSD_M1_202101040100_202106302354", "XAUUSD_M1_202107010100_202112312354",
    "XAUUSD_M1_202201030100_202206302354", "XAUUSD_M1_202207010100_202212302354",
    "XAUUSD_M1_202301030100_202306302354", "XAUUSD_M1_202307030101_202312292354",
    "XAUUSD_M1_202401020101_202406282357", "XAUUSD_M1_202407010100_202412312357",
    "XAUUSD_M1_202501020101_202509292357", "XAUUSD_M1_202510010101_202512312357",
]


def download_gold_long():
    d = os.path.join(DATA, "gold_long")
    os.makedirs(d, exist_ok=True)
    for f in GOLD_LONG_FILES:
        dest = os.path.join(d, f + ".csv")
        if os.path.exists(dest) and os.path.getsize(dest) > 1_000_000:
            continue
        print("download", f, "...", flush=True)
        url = f"https://raw.githubusercontent.com/{GOLD_LONG_REPO}/HEAD/data/{f}.csv"
        try:
            urllib.request.urlretrieve(url, dest)
        except Exception:
            with open(dest, "wb") as fh:
                subprocess.run(["gh", "api", "-H", "Accept: application/vnd.github.raw",
                                f"repos/{GOLD_LONG_REPO}/contents/data/{f}.csv"], stdout=fh, check=True)


def load_gold_long():
    d = os.path.join(DATA, "gold_long")
    parts = []
    for f in GOLD_LONG_FILES:
        x = pd.read_csv(os.path.join(d, f + ".csv"), sep="\t")
        x.columns = [c.strip("<>").lower() for c in x.columns]
        x["time"] = pd.to_datetime(x["date"] + " " + x["time"], format="%Y.%m.%d %H:%M:%S")
        parts.append(x[["time", "open", "high", "low", "close"]])
    df = pd.concat(parts).drop_duplicates("time").sort_values("time").reset_index(drop=True)
    return df


def _download(path, dest):
    # ১) raw.githubusercontent ; ২) ব্যর্থ হলে `gh api` (কিছু নেটওয়ার্কে raw ব্লক থাকে)
    url = f"https://raw.githubusercontent.com/{REPO}/{BRANCH}/{path}"
    try:
        urllib.request.urlretrieve(url, dest)
        return
    except Exception:
        pass
    with open(dest, "wb") as f:
        subprocess.run(["gh", "api", "-H", "Accept: application/vnd.github.raw",
                        f"repos/{REPO}/contents/{path}"], stdout=f, check=True)


def download(names=None):
    os.makedirs(DATA, exist_ok=True)
    for name, path in FILES.items():
        if names and name not in names:
            continue
        dest = os.path.join(DATA, f"{name}_M1.csv")
        if os.path.exists(dest) and os.path.getsize(dest) > 1_000_000:
            continue
        print("download", name, "...", flush=True)
        _download(path, dest)


def load_m1(name):
    """UTC-naive timestamp index সহ OHLC DataFrame (duplicate/অসম্পূর্ণ সারি বাদ)।"""
    p = os.path.join(DATA, f"{name}_M1.csv")
    df = pd.read_csv(p, sep="\t")
    df.columns = [c.strip().lower() for c in df.columns]
    df["time"] = pd.to_datetime(df["time"])
    df = df.dropna(subset=["open", "high", "low", "close"])
    df = df.drop_duplicates("time").sort_values("time").reset_index(drop=True)
    return df[["time", "open", "high", "low", "close"]]


if __name__ == "__main__":
    download(sys.argv[1:] or None)
    download_gold_long()
    for n in FILES:
        d = load_m1(n)
        print(f"{n:7s} {len(d):7d} bars  {d.time.iloc[0]} → {d.time.iloc[-1]}")
    g = load_gold_long()
    print(f"GOLD(src2) {len(g):7d} bars  {g.time.iloc[0]} → {g.time.iloc[-1]}")
