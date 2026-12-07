"""
🎛️ Runtime State (dashboard ↔ trading engine ভাগ করা নিয়ন্ত্রণ)
==============================================================
dashboard থেকে আপনি যা বাছবেন (কোন pair trade হবে, pause কিনা) তা একটা
JSON ফাইলে লেখা হয়; trading engine প্রতি লুপে সেটা পড়ে — তাই dashboard-এ
checkbox বদলালেই live trade পাল্টায় (restart ছাড়াই)।

engine ↔ dashboard দুই দিকেই কাজ করে:
  - dashboard লেখে: selected_pairs, paused, close_all
  - engine লেখে: status (equity, open trades, প্রতি pair-এর analysis)
"""
import json
import os
import threading
from settings import CONFIG

_HERE = os.path.dirname(os.path.abspath(__file__))
CONTROL_FILE = os.path.join(_HERE, "control_state.json")
STATUS_FILE = os.path.join(_HERE, "live_status.json")

_lock = threading.Lock()


# ---------------- control (dashboard -> engine) ----------------
def _default_control():
    return {
        # ডিফল্টে শুধু Gold trade হবে (মূল focus)। dashboard-এ checkbox দিয়ে
        # অন্য pair যোগ/বাদ করতে পারবেন।
        "selected_pairs": [CONFIG.data.symbol],  # = "XAUUSDm" (Gold)
        "paused": False,
        "close_all": False,
        "stop": False,
    }


def load_control() -> dict:
    if not os.path.exists(CONTROL_FILE):
        save_control(_default_control())
    try:
        with open(CONTROL_FILE, encoding="utf-8") as f:
            d = json.load(f)
        # missing key পূরণ
        base = _default_control()
        base.update(d)
        return base
    except Exception:
        return _default_control()


def save_control(d: dict):
    with _lock:
        try:
            with open(CONTROL_FILE, "w", encoding="utf-8") as f:
                json.dump(d, f, indent=2)
        except Exception:
            pass


def update_control(**kwargs):
    d = load_control()
    d.update(kwargs)
    save_control(d)
    return d


# ---------------- status (engine -> dashboard) ----------------
def save_status(status: dict):
    with _lock:
        try:
            with open(STATUS_FILE, "w", encoding="utf-8") as f:
                json.dump(status, f, indent=2, default=str)
        except Exception:
            pass


def load_status() -> dict:
    if not os.path.exists(STATUS_FILE):
        return {}
    try:
        with open(STATUS_FILE, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}
