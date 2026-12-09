"""
Quotex সিগন্যাল + পেপার-ট্রেড বট (READ-ONLY — কখনো আসল অর্ডার পাঠায় না)

  python signal_bot.py --replay                  # অফলাইন: গবেষণার ডাটায় রিপ্লে, key লাগে না
  python signal_bot.py --replay --symbols XAUUSD,EURUSD --payout 0.90
  python signal_bot.py                           # লাইভ: .env-এর FEED (cbtraders / otcharts) থেকে

প্রতি মিনিটে (ক্যান্ডেল বন্ধ হওয়ার ~3 সেকেন্ড পরে):
  ১) প্রতিটা symbol-এর বন্ধ M1 ক্যান্ডেল আনে
  ২) চলমান পেপার-ট্রেডের ফল মেলায়
  ৩) rsi_bb_rev সিগন্যাল + payout-গেট (payout < MIN_PAYOUT হলে সিগন্যাল নেই)
  ৪) সিগন্যাল কনসোলে/টেলিগ্রামে দেখায় আর পেপার-বুকে ভার্চুয়াল ট্রেড খোলে
"""
import argparse
import json
import os
import sys
import time
import urllib.parse
import urllib.request

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from qx.feeds import CBTradersFeed, OTChartsFeed, ReplayFeed  # noqa: E402
from qx.paper import Limits, PaperBook  # noqa: E402
from qx.payoff import breakeven, normalize_payout  # noqa: E402
from qx.signals import RESEARCH_WINRATE, latest_signal  # noqa: E402


def load_env(path=os.path.join(HERE, ".env")):
    if not os.path.exists(path):
        return
    for line in open(path, encoding="utf-8"):
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def env(k, d=None):
    v = os.environ.get(k)
    return d if v in (None, "") else v


def telegram(text):
    tok, chat = env("TELEGRAM_BOT_TOKEN"), env("TELEGRAM_CHAT_ID")
    if not (tok and chat):
        return
    try:
        data = urllib.parse.urlencode({"chat_id": chat, "text": text}).encode()
        urllib.request.urlopen(f"https://api.telegram.org/bot{tok}/sendMessage", data=data, timeout=10)
    except Exception as e:  # টেলিগ্রাম ব্যর্থ হলেও বট চলবে
        print("telegram error:", e)


def make_book(journal=None):
    lim = Limits(stake=float(env("PAPER_STAKE", 1.0)),
                 max_trades_per_day=int(env("MAX_TRADES_PER_DAY", 20)),
                 max_daily_loss=float(env("MAX_DAILY_LOSS", 5.0)),
                 max_consec_losses=int(env("MAX_CONSEC_LOSSES", 4)))
    return PaperBook(balance=float(env("PAPER_BALANCE", 100.0)), limits=lim, journal_path=journal)


def tick(feed, book, symbols, manual_payout, min_payout, expiry, verbose=True):
    now = feed.now()
    for sym in symbols:
        try:
            c = feed.closed_candles(sym, 120)
        except Exception as e:
            print(f"[{sym}] ডাটা আনা যায়নি: {e}")
            continue
        for t in book.resolve(sym, c, now):
            if verbose:
                print(f"  ✔ {t.symbol} {t.direction} {t.status} pnl={t.pnl:+.2f} bal={book.balance:.2f}")
        live = feed.payout(sym)
        payout = live if live is not None else manual_payout
        sig = latest_signal(sym, c, payout, min_payout=min_payout, expiry_min=expiry)
        if sig is None:
            continue
        tr = book.open(sig, now)
        msg = (f"📊 {sig.symbol} {sig.direction} | এক্সপায়ারি {sig.expiry_min} মিনিট | দাম {sig.price}"
               f" | payout {sig.payout:.0%} ({'ফিড' if live is not None else 'ম্যানুয়াল'})"
               f" | {sig.note} | EV {sig.ev:+.1%}/ট্রেড" + ("" if tr else " | (পেপার-সীমার কারণে নেওয়া হয়নি)"))
        if verbose:
            print(now.strftime("%Y-%m-%d %H:%M"), msg)
        if tr and not isinstance(feed, ReplayFeed):
            telegram(msg + "\n⚠️ শুধু শিক্ষামূলক/পেপার। আসল টাকা নয়।")


def run_replay(args):
    sys.path.insert(0, os.path.join(HERE, "research"))
    from fetch_m1 import load_m1
    syms = args.symbols.split(",")
    data = {}
    for s in syms:
        df = load_m1(s)
        data[s] = df.iloc[-args.bars:] if args.bars else df
    # সব symbol-এর সময় এক রাখা: প্রথমটার ঘড়ি দিয়ে চলে
    feed = ReplayFeed(data, payouts={s: args.payout for s in syms})
    book = make_book()
    book.limits.max_trades_per_day = 10 ** 6 if args.no_limits else book.limits.max_trades_per_day
    book.limits.max_daily_loss = 10 ** 9 if args.no_limits else book.limits.max_daily_loss
    book.limits.max_consec_losses = 10 ** 6 if args.no_limits else book.limits.max_consec_losses
    steps = 0
    while feed.step():
        tick(feed, book, syms, args.payout, args.min_payout, args.expiry, verbose=args.verbose)
        steps += 1
    st = book.stats()
    print(f"\nরিপ্লে শেষ: {steps:,} মিনিট, symbols={syms}, payout={args.payout:.0%}")
    print(json.dumps(st, ensure_ascii=False, indent=1))
    return st


def run_live(args):
    load_env()
    kind = env("FEED", "cbtraders").lower()
    feed = (CBTradersFeed(env("CBTRADERS_API_KEY", "")) if kind == "cbtraders"
            else OTChartsFeed(env("OTCHARTS_API_KEY", "")))
    syms = [s.strip() for s in env("SYMBOLS", "XAUUSD,EURUSD").split(",") if s.strip()]
    if env("ALLOW_OTC", "0") != "1":
        otc = [s for s in syms if s.lower().endswith("_otc")]
        if otc:
            print("⛔ OTC symbol বাদ দেওয়া হলো (OTC দাম ব্রোকার নিজে বানায়; কোনো যাচাই-করা edge নেই):", otc)
        syms = [s for s in syms if s not in otc]
    manual = normalize_payout(env("MANUAL_PAYOUT", "0")) or None
    min_p = normalize_payout(env("MIN_PAYOUT", "0.90"))
    expiry = int(env("EXPIRY_MIN", 3))
    os.makedirs(os.path.join(HERE, "journal"), exist_ok=True)
    book = make_book(os.path.join(HERE, "journal", "paper_trades.csv"))
    print(f"লাইভ পেপার মোড | feed={kind} | symbols={syms} | MIN_PAYOUT={min_p:.0%} "
          f"(BE {breakeven(min_p):.1%}, গবেষণার win-rate {RESEARCH_WINRATE:.1%}) | expiry={expiry}m")
    print("⚠️ এই বট কোনো আসল ট্রেড করে না। Ctrl+C দিয়ে বন্ধ।")
    while True:
        time.sleep(60 - time.time() % 60 + 3)       # ক্যান্ডেল বন্ধের ৩ সেকেন্ড পরে
        tick(feed, book, syms, manual, min_p, expiry)
        if int(time.time() // 60) % 30 == 0:
            print("📈 পরিসংখ্যান:", json.dumps(book.stats(), ensure_ascii=False))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--replay", action="store_true")
    ap.add_argument("--symbols", default="XAUUSD")
    ap.add_argument("--payout", type=float, default=0.90)
    ap.add_argument("--min-payout", type=float, default=0.90)
    ap.add_argument("--expiry", type=int, default=3)
    ap.add_argument("--bars", type=int, default=20000, help="রিপ্লেতে শেষ কতগুলো ক্যান্ডেল (0 = সব)")
    ap.add_argument("--no-limits", action="store_true", help="রিপ্লেতে দৈনিক সীমা বন্ধ (গবেষণার জন্য)")
    ap.add_argument("--verbose", action="store_true")
    a = ap.parse_args()
    run_replay(a) if a.replay else run_live(a)
