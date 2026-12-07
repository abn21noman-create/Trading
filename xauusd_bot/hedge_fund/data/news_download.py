"""
📡 স্বয়ংক্রিয় News Calendar ডাউনলোডার
=====================================
high-impact economic events (FOMC/NFP/CPI ইত্যাদি) ডাউনলোড করে
data/news_events.csv-তে সেভ করে — যাতে news-blackout filter আসল event
ব্যবহার করে (sample-এর বদলে)।

উৎসের ক্রম:
  1. MT5 built-in economic calendar (terminal খোলা থাকলে, সবচেয়ে নির্ভরযোগ্য)
  2. ফ্রি পাবলিক calendar (jblanked / nfs — internet দিয়ে)
  কিছু না পেলে: বিদ্যমান CSV রেখে দেয় (মুছে না)।

চালাতে:  python data/news_download.py
পরামর্শ: দিনে একবার (বা সপ্তাহে) চালান, অথবা watchdog/start.py auto করে।
"""
import os
import sys
import csv
import json
import urllib.request
from datetime import datetime, timezone, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from settings import CONFIG
from utils.logger import get_logger

log = get_logger("news-dl")

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "news_events.csv")

# যেসব currency gold-কে নাড়ায় (USD প্রধান)
RELEVANT_CCY = {"USD", "ALL", ""}


def _write(events):
    """events: list of (datetime_utc, impact, title) -> CSV।"""
    if not events:
        return 0
    events = sorted(set(events), key=lambda e: e[0])
    with open(OUT, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["time_utc", "impact", "title"])
        for t, imp, title in events:
            w.writerow([t.isoformat(), imp, title])
    return len(events)


def from_mt5():
    """MT5 terminal-এর built-in calendar থেকে (সবচেয়ে ভালো)।"""
    try:
        import MetaTrader5 as mt5
    except ImportError:
        return None
    if not mt5.initialize(**({"path": CONFIG.mt5.path} if CONFIG.mt5.path else {})):
        return None
    if not hasattr(mt5, "calendar_value_history"):
        mt5.shutdown()
        return None
    try:
        now = datetime.now(timezone.utc)
        frm = now - timedelta(days=1)
        to = now + timedelta(days=14)
        values = mt5.calendar_value_history(frm, to)
        if not values:
            mt5.shutdown()
            return None
        imp_map = {0: "none", 1: "low", 2: "medium", 3: "high"}
        events = []
        for v in values:
            imp = imp_map.get(getattr(v, "importance", 0), "low")
            if imp not in ("high", "medium"):
                continue
            t = datetime.fromtimestamp(v.time, tz=timezone.utc)
            title = "MT5 event"
            try:
                ev = mt5.calendar_event_by_id(v.event_id)
                if ev is not None:
                    title = ev.name
            except Exception:
                pass
            events.append((t, imp, title))
        mt5.shutdown()
        return events
    except Exception as e:
        log.warning(f"MT5 calendar পড়া যায়নি: {e}")
        try:
            mt5.shutdown()
        except Exception:
            pass
        return None


def from_jblanked():
    """
    ফ্রি পাবলিক forex calendar (jblanked mirror)। internet লাগে।
    এই endpoint চলতি সপ্তাহের events দেয়।
    """
    urls = [
        "https://www.jblanked.com/news/api/forex-factory/calendar/week/",
        "https://nfs.faireconomy.media/ff_calendar_thisweek.json",
    ]
    for url in urls:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=12) as r:
                data = json.load(r)
        except Exception as e:
            log.warning(f"{url[:40]}... ব্যর্থ: {e}")
            continue

        events = []
        items = data if isinstance(data, list) else data.get("events", data)
        for it in items:
            try:
                imp = str(it.get("impact", it.get("importance", ""))).lower()
                if "high" in imp:
                    imp = "high"
                elif "med" in imp:
                    imp = "medium"
                else:
                    continue   # শুধু high/medium রাখি
                ccy = str(it.get("country", it.get("currency", ""))).upper()
                if ccy not in RELEVANT_CCY and ccy not in ("US", "USA"):
                    # gold মূলত USD-চালিত; অন্য major-ও রাখা যায়, কিন্তু USD প্রধান
                    if ccy not in ("EUR", "GBP", "JPY"):
                        continue
                # সময় parse (একাধিক format হতে পারে)
                t = None
                for key in ("date", "datetime", "time"):
                    val = it.get(key)
                    if not val:
                        continue
                    try:
                        t = datetime.fromisoformat(str(val).replace("Z", "+00:00"))
                        break
                    except Exception:
                        continue
                if t is None:
                    continue
                if t.tzinfo is None:
                    t = t.replace(tzinfo=timezone.utc)
                title = it.get("title") or it.get("event") or f"{ccy} event"
                events.append((t.astimezone(timezone.utc), imp, f"{ccy}: {title}"))
            except Exception:
                continue
        if events:
            return events
    return None


def main():
    log.info("📡 News calendar ডাউনলোড শুরু...")
    events = from_mt5()
    src = "MT5 calendar"
    if not events:
        events = from_jblanked()
        src = "public calendar (internet)"

    if not events:
        log.warning("কোনো calendar পাওয়া যায়নি। বিদ্যমান CSV অপরিবর্তিত রইল।")
        log.warning("(MT5 খুলুন অথবা internet দিন; নাহলে sample CSV ব্যবহার হবে।)")
        return

    n = _write(events)
    log.info(f"✅ {src} থেকে {n} high/medium event সেভ হলো: {OUT}")
    # পরের কয়েকটা দেখাই
    upcoming = [e for e in sorted(events) if e[0] >= datetime.now(timezone.utc)][:5]
    if upcoming:
        log.info("পরবর্তী events:")
        for t, imp, title in upcoming:
            log.info(f"   {t.strftime('%Y-%m-%d %H:%M')} UTC | {imp:<6} | {title}")


if __name__ == "__main__":
    main()
