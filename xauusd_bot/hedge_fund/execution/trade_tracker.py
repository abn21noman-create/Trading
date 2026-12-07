"""
💰 Trade Close Tracker
======================
খোলা position-গুলো নজরে রাখে এবং কোনোটা ক্লোজ হলে (SL/TP/manual যেভাবেই হোক)
সেটা শনাক্ত করে:
  - আসল P&L journal-এ লগ করে (CLOSE event)
  - two-loss / day-guard-কে জানায় (লস হলে consec_losses বাড়ে)
  - Telegram-এ লাভ/লস alert পাঠায়

কীভাবে কাজ করে: প্রতি লুপে এই বটের (magic) খোলা position-এর ticket-সেট তুলনা
করে। আগে ছিল কিন্তু এখন নেই => ক্লোজ হয়েছে => MT5 deal history থেকে P&L নেয়।

শুধু live (MT5 connected) mode-এ; DRY_RUN-এ চুপচাপ skip।
"""
from datetime import datetime, timedelta
from settings import CONFIG
from utils.journal import log_event
from utils.notifier import send as tg_send
from utils.logger import get_logger

log = get_logger("tracker")


class TradeTracker:
    def __init__(self):
        self._known = {}          # ticket -> {dir, entry, lot}
        self._inited = False

    def _current_positions(self, broker):
        """এই বটের এখনকার খোলা position {ticket: info}।"""
        out = {}
        if not getattr(broker, "connected", False):
            return out
        try:
            pos = broker.mt5.positions_get(symbol=CONFIG.data.symbol)
            if pos:
                for p in pos:
                    if p.magic == CONFIG.exec.magic:
                        out[p.ticket] = {
                            "dir": "BUY" if p.type == 0 else "SELL",
                            "entry": p.price_open, "lot": p.volume,
                        }
        except Exception:
            pass
        return out

    def _closed_pnl(self, broker, ticket):
        """deal history থেকে এই position-এর realized P&L (commission/swap সহ)।"""
        try:
            mt5 = broker.mt5
            frm = datetime.now() - timedelta(days=3)
            deals = mt5.history_deals_get(frm, datetime.now() + timedelta(minutes=1))
            if not deals:
                return None
            pnl = 0.0
            found = False
            for d in deals:
                if getattr(d, "position_id", None) == ticket:
                    pnl += d.profit + getattr(d, "commission", 0) + getattr(d, "swap", 0)
                    found = True
            return pnl if found else None
        except Exception:
            return None

    def poll(self, broker, day_guard=None, alpha_score: float = 0.0):
        """
        প্রতি লুপে একবার ডাকুন। নতুন close থাকলে handle করে।
        return: এই poll-এ যত trade ক্লোজ হলো তার সংখ্যা।
        """
        if CONFIG.exec.dry_run or not getattr(broker, "connected", False):
            return 0

        current = self._current_positions(broker)

        # প্রথমবার শুধু baseline সেট করি (পুরোনো trade ভুলভাবে close ধরব না)
        if not self._inited:
            self._known = current
            self._inited = True
            return 0

        closed_tickets = [t for t in self._known if t not in current]
        n_closed = 0
        equity = broker.equity()

        for ticket in closed_tickets:
            info = self._known.get(ticket, {})
            pnl = self._closed_pnl(broker, ticket)
            if pnl is None:
                pnl = 0.0

            # journal + guard + alert
            log_event("CLOSE", info.get("dir", ""), info.get("lot", 0.0),
                      0.0, 0.0, 0.0, alpha_score, equity,
                      note=f"ticket={ticket} pnl={pnl:.2f}")
            if day_guard is not None:
                day_guard.on_trade_closed(pnl)

            if CONFIG.notify.notify_trades:
                emoji = "✅" if pnl >= 0 else "🔻"
                tg_send(f"{emoji} <b>Trade Closed</b> {info.get('dir','')} "
                        f"{CONFIG.data.symbol}\n"
                        f"P&L: <b>${pnl:.2f}</b> | Equity: ${equity:.2f}")
            log.info(f"{'✅' if pnl>=0 else '🔻'} closed ticket={ticket} "
                     f"P&L=${pnl:.2f}")
            n_closed += 1

        self._known = current
        return n_closed
