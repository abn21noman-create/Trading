"""
🆕 Research Round 5 — BTC-তে একদম নতুন (২০২৩-১০ … ২০২৬-১২) ডাটায় DEFAULT strategy-র যাচাই
==========================================================================================
Round 4-এ DEFAULT (donchian 192h, 3×ATR, H1) gold দেখে বাছা হয়েছিল, তারপর কিছু না বদলে
BTC-তে +0.583R/trade (t 3.8, ২০১৭–২০২৩-০৯) পেয়েছিল। তার পরের ৩+ বছর কখনো দেখা হয়নি।

তৃতীয়, স্বাধীন data উৎস: ff137/bitstamp-btcusd-minute-data (Bitstamp 1-মিনিট, UTC, প্রতিদিন আপডেট)
→ H1-এ রূপান্তর।

নিয়মগুলো ফল দেখার **আগে** লেখা (pre-registered), পরে বদলানো হয়নি:
F1. নতুন সময় (২০২৩-১০-০১ … ডাটার শেষ), DEFAULT, Exness Standard খরচ (Round 4-এর মতো দামের অনুপাতে)।
      মূল পাস-নিয়ম: গড় R > 0।   শক্ত পাস: t > 1.65 (এক-দিকে 5%)।
      পাশাপাশি: খরচ ×2, long/short আলাদা, সবচেয়ে বড় drawdown (R)।
F2. data feed যাচাই: একই ২০১৭-১২ … ২০২৩-০৯ সময়ে Bitstamp বনাম Round 4-এর উৎস-২ — ফল কাছাকাছি হলে
    Round 4-এর ফল data-feed-এর কারসাজি নয়।
F3. বছর অনুযায়ী (Bitstamp, ২০১৭ … ২০২৬)।
কোনো parameter বদলানো/বাছা হয় না। ETH-এর নতুন ডাটা পাওয়া যায়নি (LFS/অন্য host) — তাই শুধু BTC।

চালানো:  python research/validate_fresh.py      (প্রথমবার ~150MB ডাউনলোড, gh CLI লাগে)
"""
from __future__ import annotations

import gzip
import io
import os
import subprocess
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from research.fetch_history import OUT, load_src2                     # noqa: E402
from research.validate_default import run, stats                      # noqa: E402

REPO = "ff137/bitstamp-btcusd-minute-data"
FILES = ["data/historical/btcusd_bitstamp_1min_2012-2025.csv.gz", "data/updates/btcusd_bitstamp_1min_latest.csv"]
H1 = os.path.join(OUT, "BTCUSD_bitstamp_h1.csv")
FRESH_FROM = pd.Timestamp("2023-10-01", tz="UTC")
R4_FROM, R4_TO = pd.Timestamp("2017-12-01", tz="UTC"), pd.Timestamp("2023-10-01", tz="UTC")


def _raw(path: str) -> bytes:
    return subprocess.run(["gh", "api", "-H", "Accept: application/vnd.github.raw", f"repos/{REPO}/contents/{path}"],
                          capture_output=True, check=True).stdout


def build_h1() -> pd.DataFrame:
    if os.path.exists(H1):
        d = pd.read_csv(H1)
        d["time"] = pd.to_datetime(d["time"], utc=True)
        return d
    os.makedirs(OUT, exist_ok=True)
    parts = []
    for f in FILES:
        b = _raw(f)
        if f.endswith(".gz"):
            b = gzip.decompress(b)
        m = pd.read_csv(io.BytesIO(b))
        m = m[m["timestamp"] >= 1483228800]                      # ২০১৭ থেকে
        parts.append(m)
    m = pd.concat(parts).drop_duplicates("timestamp").sort_values("timestamp")
    m = m[(m["volume"] > 0) | (m["high"] != m["low"])]           # ট্রেড-হীন ফাঁকা মিনিট বাদ
    m["time"] = pd.to_datetime(m["timestamp"], unit="s", utc=True)
    h = m.set_index("time").resample("1h").agg({"open": "first", "high": "max", "low": "min", "close": "last"}).dropna()
    h = h.reset_index()
    h.to_csv(H1, index=False)
    return h


def main():
    pd.set_option("display.width", 200)
    ff = lambda x: f"{x:.3f}"
    h = build_h1()
    print(f"Bitstamp BTC H1: {len(h)} bar, {h['time'].iloc[0]} … {h['time'].iloc[-1]}\n")
    tr = run(h, "BTCUSD")

    fresh = tr[tr["entry_time"] >= FRESH_FROM]
    tr2 = run(h, "BTCUSD", mult=2.0)
    s = stats(fresh)
    s2 = stats(tr2[tr2["entry_time"] >= FRESH_FROM])
    print("── F1: একদম নতুন সময় (২০২৩-১০ … এখন) ──")
    print(pd.DataFrame([{"period": "নতুন, খরচ ×1", **s}, {"period": "নতুন, খরচ ×2", **s2}]).to_string(index=False, float_format=ff))
    verdict = "✅ শক্ত পাস (t>1.65)" if s["mean_R"] > 0 and s["t"] > 1.65 else "✅ পাস (গড় R>0)" if s["mean_R"] > 0 else "❌ ফেল"
    print("রায়:", verdict, "\n")

    print("── F2: data feed যাচাই (২০১৭-১২ … ২০২৩-০৯) ──")
    old = tr[(tr["entry_time"] >= R4_FROM) & (tr["entry_time"] < R4_TO)]
    src2 = run(load_src2("BTCUSD"), "BTCUSD")
    src2 = src2[(src2["entry_time"] >= R4_FROM) & (src2["entry_time"] < R4_TO)]
    print(pd.DataFrame([{"feed": "Bitstamp", **stats(old)}, {"feed": "উৎস-২ (Round 4)", **stats(src2)}]).to_string(index=False, float_format=ff))

    print("\n── F3: বছর অনুযায়ী (Bitstamp) ──")
    tr["y"] = tr["exit_time"].dt.year
    print(tr.groupby("y")["r_net"].agg(["count", "mean", "sum"]).T.round(2).to_string())
    q = fresh.copy()
    q["q"] = q["exit_time"].dt.to_period("Q").astype(str)
    print("\nনতুন সময়, ত্রৈমাসিক (R যোগফল):")
    print(q.groupby("q")["r_net"].agg(["count", "sum"]).T.round(1).to_string())


if __name__ == "__main__":
    main()
