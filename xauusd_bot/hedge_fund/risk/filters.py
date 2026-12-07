"""
🛡️ Gold Trade Filters (2026 best-practice গবেষণা-ভিত্তিক)
========================================================
গবেষণায় প্রমাণিত — gold account blow-up-এর প্রধান কারণ:
  1. news (FOMC/NFP/CPI) এর সময় trade
  2. Asian session-এর চওড়া spread / choppy move
  3. spread বেশি থাকা অবস্থায় entry
  4. পরপর লসের পর "revenge trading"

এই module সেই চারটাই আটকায়।
"""
from datetime import datetime, timezone, timedelta
from settings import CONFIG
from utils.logger import get_logger

log = get_logger("filters")


# ----------------------------------------------------------------------
#  1) Session filter — শুধু ভালো সময়ে trade
# ----------------------------------------------------------------------
def session_ok(now_utc: datetime | None = None) -> tuple[bool, str]:
    f = CONFIG.filters
    if not f.use_session_filter:
        return True, ""
    now = now_utc or datetime.now(timezone.utc)
    hour = now.hour
    if hour in f.allowed_hours_utc:
        return True, ""
    return False, f"⏰ session বন্ধ (UTC {hour}:00 — Asian/low-liquidity)"


# ----------------------------------------------------------------------
#  2) Spread filter — চওড়া spread-এ trade বাদ
# ----------------------------------------------------------------------
def spread_ok(broker) -> tuple[bool, str]:
    f = CONFIG.filters
    if not f.use_spread_filter or not getattr(broker, "connected", False):
        return True, ""
    try:
        tick = broker.mt5.symbol_info_tick(CONFIG.data.symbol)
        if tick is None:
            return True, ""
        spread = abs(tick.ask - tick.bid)
        if spread > f.max_spread_price:
            return False, f"📏 spread বেশি (${spread:.2f} > ${f.max_spread_price})"
    except Exception:
        pass
    return True, ""


# ----------------------------------------------------------------------
#  3) News filter — high-impact event-এর আশেপাশে trade বন্ধ
# ----------------------------------------------------------------------
class NewsGuard:
    """
    economic calendar থেকে high-impact event সময় নিয়ে ±N মিনিট trade আটকায়।
    উৎসের ক্রম:
      1. MT5 built-in calendar (mt5.calendar_*) — থাকলে
      2. data/news_events.csv — আপনি manually দিতে পারেন
         (কলাম: time_utc,impact,title; time ISO format)
    কিছু না থাকলে filter চুপচাপ বন্ধ থাকে (trade আটকায় না)।
    """
    def __init__(self):
        self.events = []          # list of (datetime_utc, impact, title)
        self._loaded = False

    def _load_csv(self):
        import os, csv
        path = os.path.join(os.path.dirname(os.path.dirname(
            os.path.abspath(__file__))), "data", "news_events.csv")
        if not os.path.exists(path):
            return
        try:
            with open(path, encoding="utf-8") as fp:
                for row in csv.DictReader(fp):
                    t = datetime.fromisoformat(row["time_utc"])
                    if t.tzinfo is None:
                        t = t.replace(tzinfo=timezone.utc)
                    self.events.append((t, row.get("impact", "high").lower(),
                                        row.get("title", "")))
            if self.events:
                log.info(f"📰 news_events.csv থেকে {len(self.events)} event লোড।")
        except Exception as e:
            log.warning(f"news CSV পড়া যায়নি: {e}")

    def _load_mt5(self, broker):
        if not getattr(broker, "connected", False):
            return
        mt5 = broker.mt5
        if not hasattr(mt5, "calendar_value_history"):
            return
        try:
            now = datetime.now(timezone.utc)
            frm = now - timedelta(hours=6)
            to = now + timedelta(hours=12)
            values = mt5.calendar_value_history(frm, to)
            if not values:
                return
            imp_map = {0: "none", 1: "low", 2: "medium", 3: "high"}
            for v in values:
                imp = imp_map.get(getattr(v, "importance", 0), "low")
                t = datetime.fromtimestamp(v.time, tz=timezone.utc)
                self.events.append((t, imp, "MT5 event"))
            log.info(f"📰 MT5 calendar থেকে {len(self.events)} event।")
        except Exception:
            pass

    def ensure_loaded(self, broker=None):
        if self._loaded:
            return
        self._load_mt5(broker)
        if not self.events:
            self._load_csv()
        self._loaded = True

    def ok(self, broker=None, now_utc: datetime | None = None) -> tuple[bool, str]:
        f = CONFIG.filters
        if not f.use_news_filter:
            return True, ""
        self.ensure_loaded(broker)
        if not self.events:
            return True, ""    # calendar নেই => আটকাবে না
        now = now_utc or datetime.now(timezone.utc)
        window = timedelta(minutes=f.news_block_minutes)
        rank = {"low": 1, "medium": 2, "high": 3}
        min_rank = rank.get(f.news_min_impact, 3)
        for t, imp, title in self.events:
            if rank.get(imp, 0) < min_rank:
                continue
            if abs((now - t).total_seconds()) <= window.total_seconds():
                return False, f"📰 news blackout ({title or imp}, ±{f.news_block_minutes}m)"
        return True, ""


# ----------------------------------------------------------------------
#  4) Two-loss / daily trade limiter
# ----------------------------------------------------------------------
class DayGuard:
    """পরপর ২ লস বা দিনে সর্বোচ্চ trade হলে আজকের মতো থামায়।"""
    def __init__(self):
        from datetime import datetime, timezone
        self.day = datetime.now(timezone.utc).date()
        self.consec_losses = 0
        self.trades_today = 0
        self.blocked = False

    def _roll_day(self, now):
        d = now.date()
        if self.day != d:
            self.day = d
            self.consec_losses = 0
            self.trades_today = 0
            self.blocked = False

    def on_trade_opened(self):
        self.trades_today += 1

    def on_trade_closed(self, pnl: float):
        if pnl < 0:
            self.consec_losses += 1
        else:
            self.consec_losses = 0

    def ok(self, now_utc: datetime | None = None) -> tuple[bool, str]:
        r = CONFIG.risk
        now = now_utc or datetime.now(timezone.utc)
        self._roll_day(now)
        if r.two_loss_rule and self.consec_losses >= 2:
            return False, "✌️ পরপর ২ লস — আজকের মতো বন্ধ (revenge-trade রোধ)"
        # max_trades_per_day = 0 মানে সীমাহীন (ভালো trade পেলেই নেবে)
        if r.max_trades_per_day > 0 and self.trades_today >= r.max_trades_per_day:
            return False, f"🔢 আজকের trade সীমা ({r.max_trades_per_day}) পূর্ণ"
        return True, ""


def all_filters_ok(broker, news_guard: NewsGuard, day_guard: DayGuard
                   ) -> tuple[bool, str]:
    """সব ফিল্টার একসাথে চেক — যেকোনো একটা ফেল করলে trade বাদ।"""
    for ok, reason in (
        session_ok(),
        spread_ok(broker),
        news_guard.ok(broker),
        day_guard.ok(),
    ):
        if not ok:
            return False, reason
    return True, ""
