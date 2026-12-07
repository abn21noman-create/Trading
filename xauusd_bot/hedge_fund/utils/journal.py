"""
Trade Journal
=============
প্রতিটা trade/event একটা CSV-তে লগ করে — যাতে পরে বিশ্লেষণ করা যায়
(কোন সময়/regime-এ ভালো করে, win-rate কেমন ইত্যাদি)। হেজ ফান্ডে এটাকে
"post-trade analysis" বলে।
"""
import os
import csv
from datetime import datetime
from settings import CONFIG

_FIELDS = ["timestamp", "event", "direction", "symbol", "lot", "price",
           "sl", "tp", "alpha_score", "equity", "note"]


def _path() -> str:
    return CONFIG.exec.journal_file


def log_event(event: str, direction: str = "", lot: float = 0.0,
              price: float = 0.0, sl: float = 0.0, tp: float = 0.0,
              alpha_score: float = 0.0, equity: float = 0.0, note: str = ""):
    """একটা সারি journal-এ যোগ করে (ফাইল না থাকলে header সহ বানায়)।"""
    path = _path()
    new = not os.path.exists(path)
    try:
        with open(path, "a", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=_FIELDS)
            if new:
                w.writeheader()
            w.writerow({
                "timestamp": datetime.now().isoformat(timespec="seconds"),
                "event": event, "direction": direction,
                "symbol": CONFIG.data.symbol, "lot": lot, "price": round(price, 2),
                "sl": round(sl, 2), "tp": round(tp, 2),
                "alpha_score": round(alpha_score, 3),
                "equity": round(equity, 2), "note": note,
            })
    except Exception:
        pass  # journal কখনো trading থামাবে না
