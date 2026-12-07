"""
🗓️ Weekly Performance Report
============================
trade journal (trades_journal.csv) পড়ে সপ্তাহের সারসংক্ষেপ বানায় ও
Telegram-এ পাঠায়: মোট trade, win-rate, মোট P&L, সেরা/খারাপ trade।

ব্যবহার:
  - live_trade নিজে থেকে সপ্তাহে একবার পাঠায় (auto)
  - অথবা ম্যানুয়াল: python utils/weekly_report.py
"""
import os
import sys
import csv
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from settings import CONFIG
from utils.logger import get_logger

log = get_logger("weekly")

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _journal_path():
    p = CONFIG.exec.journal_file
    return p if os.path.isabs(p) else os.path.join(HERE, p)


def build_summary(days: int = 7) -> str:
    path = _journal_path()
    if not os.path.exists(path):
        return "🗓️ <b>Weekly Report</b>\nএখনো কোনো trade history নেই।"

    cutoff = datetime.now() - timedelta(days=days)
    closes = []
    opens = 0
    try:
        with open(path, encoding="utf-8") as f:
            for r in csv.DictReader(f):
                try:
                    ts = datetime.fromisoformat(r.get("timestamp", ""))
                except ValueError:
                    continue
                if ts < cutoff:
                    continue
                ev = r.get("event", "")
                if ev == "OPEN":
                    opens += 1
                elif ev == "CLOSE":
                    # note থেকে pnl বের করি (note="ticket=.. pnl=..")
                    pnl = 0.0
                    note = r.get("note", "")
                    if "pnl=" in note:
                        try:
                            pnl = float(note.split("pnl=")[1].split()[0])
                        except (ValueError, IndexError):
                            pnl = 0.0
                    closes.append(pnl)
    except Exception as e:
        return f"🗓️ Weekly Report তৈরিতে সমস্যা: {e}"

    if not closes and opens == 0:
        return f"🗓️ <b>Weekly Report</b>\nগত {days} দিনে কোনো trade হয়নি।"

    wins = [p for p in closes if p > 0]
    losses = [p for p in closes if p < 0]
    total_pnl = sum(closes)
    win_rate = (len(wins) / len(closes) * 100) if closes else 0
    best = max(closes) if closes else 0
    worst = min(closes) if closes else 0
    pf = (sum(wins) / abs(sum(losses))) if losses else (float("inf") if wins else 0)
    emoji = "📈" if total_pnl >= 0 else "📉"

    return (
        f"🗓️ <b>Weekly Performance Report</b> (গত {days} দিন)\n"
        f"────────────────\n"
        f"{emoji} মোট P&L: <b>${total_pnl:.2f}</b>\n"
        f"🔄 Trade খোলা: {opens} | বন্ধ: {len(closes)}\n"
        f"✅ Win-rate: {win_rate:.0f}% ({len(wins)}W / {len(losses)}L)\n"
        f"📊 Profit factor: {pf:.2f}\n"
        f"🏆 সেরা: ${best:.2f} | 🔻 খারাপ: ${worst:.2f}\n"
        f"────────────────\n"
        f"Symbol: {CONFIG.data.symbol} | Mode: "
        f"{'🧪 DRY_RUN' if CONFIG.exec.dry_run else '🔴 LIVE'}"
    )


def send_weekly():
    from utils.notifier import send as tg_send
    msg = build_summary(7)
    tg_send(msg)
    log.info("🗓️ Weekly report পাঠানো হলো।")
    return msg


if __name__ == "__main__":
    print(build_summary(7))
    send_weekly()
