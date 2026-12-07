"""
Execution Layer (OMS/EMS) — নিরাপদ সংস্করণ
==========================================
আগের সংস্করণের সমস্যা ও সমাধান:
  - সব জায়গায় global CONFIG.data.symbol  → প্রতিটা function-এ স্পষ্ট `symbol`
    (আগে multi-pair-এ open trade গণনা ও Close-All শুধু শেষ symbol-এ হতো)
  - demo/real যাচাই ছিল না                 → require_demo হলে real account-এ connect ব্যর্থ
  - order_send-এর আগে যাচাই নেই            → order_check + filling-mode fallback
  - tick/info None হলে crash               → None check, ব্যর্থ হলে order নয়
  - volume step/min/max মানা হতো না         → spec অনুযায়ী round-down
  - SL broker-এর stops_level-এর চেয়ে কাছে   → যাচাই করে বাতিল
DRY_RUN = True হলে কোনো আসল order যায় না, শুধু লগ (paper trading)।
"""
from __future__ import annotations

from settings import CONFIG
from utils.logger import get_logger

log = get_logger("exec")


class Broker:
    def __init__(self, magic: int | None = None, require_demo: bool | None = None):
        self.mt5 = None
        self.connected = False
        self.is_demo = False
        self.magic = magic if magic is not None else CONFIG.exec.magic
        self.require_demo = CONFIG.bot.require_demo if require_demo is None else require_demo

    # ───────────────────────── connection ─────────────────────────
    def connect(self, symbols=None) -> bool:
        try:
            import MetaTrader5 as mt5
        except ImportError:
            log.warning("MetaTrader5 library নেই (শুধু Windows-এ চলে) — paper mode।")
            return False
        self.mt5 = mt5
        kwargs = {}
        if CONFIG.mt5.path:
            kwargs["path"] = CONFIG.mt5.path
        if not mt5.initialize(**kwargs):
            log.error(f"MT5 initialize ব্যর্থ: {mt5.last_error()}")
            return False
        if CONFIG.mt5.login and CONFIG.mt5.password and CONFIG.mt5.server:
            if not mt5.login(CONFIG.mt5.login, password=CONFIG.mt5.password,
                             server=CONFIG.mt5.server):
                log.error(f"Login ব্যর্থ: {mt5.last_error()}")
                mt5.shutdown()
                return False
        acc = mt5.account_info()
        if acc is None:
            log.error("account_info নেই — MT5-এ login আছে কিনা দেখুন।")
            mt5.shutdown()
            return False
        demo_mode = getattr(mt5, "ACCOUNT_TRADE_MODE_DEMO", 0)
        self.is_demo = (getattr(acc, "trade_mode", None) == demo_mode)
        if self.require_demo and not self.is_demo:
            log.error("🔒 এটা DEMO account নয়! নিরাপত্তার জন্য bot শুধু demo-তে চলে। "
                      "(settings.BotConfig.require_demo)")
            mt5.shutdown()
            return False
        term = mt5.terminal_info()
        if term is not None and not getattr(term, "trade_allowed", True):
            log.warning("⚠️ MT5-এ 'Algo Trading' বোতাম বন্ধ — order যাবে না (retcode 10027)।")
        for s in (symbols or [CONFIG.data.symbol]):
            if not mt5.symbol_select(s, True):
                log.warning(f"{s}: Market Watch-এ যোগ করা যায়নি।")
        self.connected = True
        log.info(f"✅ Connected | {'DEMO' if self.is_demo else 'REAL'} | "
                 f"Balance {acc.balance} {acc.currency}")
        return True

    # ───────────────────────── account / positions ─────────────────────────
    def account(self):
        return self.mt5.account_info() if self.connected else None

    def equity(self) -> float:
        acc = self.account()
        return float(acc.equity) if acc else CONFIG.backtest.initial_capital

    def positions(self, symbol: str | None = None) -> list:
        """এই bot-এর (magic মিলিয়ে) খোলা position — symbol না দিলে সব symbol।"""
        if not self.connected:
            return []
        pos = self.mt5.positions_get(symbol=symbol) if symbol else self.mt5.positions_get()
        if not pos:
            return []
        return [p for p in pos if p.magic == self.magic]

    def open_trades(self, symbol: str | None = None) -> int:
        """symbol=None => সব symbol মিলিয়ে মোট (portfolio-level সীমার জন্য)।"""
        return len(self.positions(symbol))

    def point(self, symbol: str | None = None) -> float:
        if not self.connected:
            return 0.01
        info = self.mt5.symbol_info(symbol or CONFIG.data.symbol)
        return info.point if info else 0.01

    def spread_price(self, symbol: str) -> float | None:
        """এখনকার spread (price এককে)। tick না পেলে None (=> caller trade করবে না)।"""
        if not self.connected:
            return None
        tick = self.mt5.symbol_info_tick(symbol)
        if tick is None or not tick.ask or not tick.bid:
            return None
        return float(tick.ask - tick.bid)

    def closed_bars(self, symbol: str, timeframe: str, n: int):
        """শুধু বন্ধ হওয়া bar (index 1 থেকে) — forming bar (0) বাদ।"""
        import pandas as pd
        if not self.connected:
            return None
        tf = getattr(self.mt5, f"TIMEFRAME_{timeframe.upper()}", None)
        if tf is None:
            raise ValueError(f"অজানা timeframe {timeframe}")
        rates = self.mt5.copy_rates_from_pos(symbol, tf, 1, n)
        if rates is None or len(rates) == 0:
            return None
        df = pd.DataFrame(rates)
        df["time"] = pd.to_datetime(df["time"], unit="s", utc=True)
        return df[["time", "open", "high", "low", "close"]]

    # ───────────────────────── order helpers ─────────────────────────
    def _filling_modes(self, symbol: str) -> list:
        mt5 = self.mt5
        info = mt5.symbol_info(symbol)
        modes = []
        fm = getattr(info, "filling_mode", 0) if info else 0
        # symbol_info.filling_mode bitmask: 1=FOK, 2=IOC
        if fm & 1:
            modes.append(mt5.ORDER_FILLING_FOK)
        if fm & 2:
            modes.append(mt5.ORDER_FILLING_IOC)
        modes.append(mt5.ORDER_FILLING_RETURN)
        for m in (mt5.ORDER_FILLING_IOC, mt5.ORDER_FILLING_FOK):
            if m not in modes:
                modes.append(m)
        return modes

    def _send_checked(self, req: dict, what: str):
        """order_check দিয়ে যাচাই করে, সঠিক filling mode খুঁজে order_send।"""
        mt5 = self.mt5
        last = None
        for fill in self._filling_modes(req["symbol"]):
            req["type_filling"] = fill
            chk = mt5.order_check(req)
            if chk is None:
                last = f"order_check None {mt5.last_error()}"
                continue
            # order_check সফল হলে retcode 0
            if chk.retcode not in (0, mt5.TRADE_RETCODE_DONE):
                last = f"order_check retcode {chk.retcode} {getattr(chk, 'comment', '')}"
                if chk.retcode == getattr(mt5, "TRADE_RETCODE_INVALID_FILL", 10030):
                    continue
                break
            res = mt5.order_send(req)
            if res is not None and res.retcode in (mt5.TRADE_RETCODE_DONE,
                                                   getattr(mt5, "TRADE_RETCODE_PLACED", 10008)):
                return res
            last = f"order_send retcode {getattr(res, 'retcode', None)} {mt5.last_error()}"
            if res is not None and res.retcode == getattr(mt5, "TRADE_RETCODE_INVALID_FILL", 10030):
                continue
            break
        log.error(f"❌ {what} ব্যর্থ: {last}")
        return None

    def _close_position(self, p, comment: str) -> bool:
        mt5 = self.mt5
        tick = mt5.symbol_info_tick(p.symbol)
        if tick is None:
            log.error(f"{p.symbol}: tick নেই — ticket {p.ticket} ক্লোজ করা গেল না।")
            return False
        is_buy = (p.type == mt5.ORDER_TYPE_BUY)
        req = {
            "action": mt5.TRADE_ACTION_DEAL, "symbol": p.symbol, "volume": p.volume,
            "type": mt5.ORDER_TYPE_SELL if is_buy else mt5.ORDER_TYPE_BUY,
            "position": p.ticket, "price": tick.bid if is_buy else tick.ask,
            "deviation": CONFIG.bot.deviation, "magic": self.magic, "comment": comment,
        }
        return self._send_checked(req, f"close {p.symbol} #{p.ticket}") is not None

    # ───────────────────────── public actions ─────────────────────────
    def close_all(self, symbol: str | None = None) -> int:
        """এই bot-এর সব খোলা position ক্লোজ — symbol না দিলে **সব symbol**।"""
        if CONFIG.exec.dry_run or not self.connected:
            log.info("🧪 [DRY_RUN] close_all অনুরোধ (আসল order নয়)।")
            return 0
        closed = sum(1 for p in self.positions(symbol) if self._close_position(p, "close_all"))
        log.info(f"🔻 close_all: {closed} trade বন্ধ।")
        return closed

    def close_symbol(self, symbol: str, comment: str = "exit") -> int:
        if CONFIG.exec.dry_run or not self.connected:
            log.info(f"🧪 [DRY_RUN] {symbol} exit (আসল order নয়)।")
            return 0
        return sum(1 for p in self.positions(symbol) if self._close_position(p, comment))

    def modify_sl(self, p, new_sl: float) -> bool:
        if CONFIG.exec.dry_run or not self.connected:
            return False
        mt5 = self.mt5
        info = mt5.symbol_info(p.symbol)
        if info is None:
            return False
        req = {"action": mt5.TRADE_ACTION_SLTP, "symbol": p.symbol, "position": p.ticket,
               "sl": round(new_sl, info.digits), "tp": p.tp, "magic": self.magic}
        res = mt5.order_send(req)
        return bool(res and res.retcode == mt5.TRADE_RETCODE_DONE)

    def market_order(self, symbol: str, direction: str, lot: float,
                     sl_distance: float, tp_distance: float = 0.0, comment: str = "v2"):
        """
        sl_distance/tp_distance: price এককে দূরত্ব (যেমন gold-এ 12.5 = $12.5)।
        tp_distance=0 => TP নেই (trend strategy: trailing stop দিয়ে বের হয়)।
        """
        if CONFIG.exec.dry_run or not self.connected:
            log.info(f"🧪 [DRY_RUN] {direction} {symbol} {lot} lot | SL দূরত্ব {sl_distance:.5g}")
            return True
        mt5 = self.mt5
        info = mt5.symbol_info(symbol)
        tick = mt5.symbol_info_tick(symbol)
        if info is None or tick is None or not tick.ask or not tick.bid:
            log.error(f"{symbol}: symbol_info/tick নেই — order বাতিল।")
            return False
        if not getattr(info, "visible", True):
            mt5.symbol_select(symbol, True)
        step = info.volume_step or 0.01
        import math
        lot = math.floor(lot / step + 1e-9) * step
        lot = round(min(lot, info.volume_max), 8)
        if lot < info.volume_min:
            log.warning(f"{symbol}: lot {lot} < min {info.volume_min} — order বাতিল।")
            return False
        min_dist = (getattr(info, "trade_stops_level", 0) or 0) * info.point
        if sl_distance <= min_dist:
            log.warning(f"{symbol}: SL দূরত্ব {sl_distance} ≤ broker সীমা {min_dist} — বাতিল।")
            return False
        if direction == "BUY":
            price, otype = tick.ask, mt5.ORDER_TYPE_BUY
            sl = price - sl_distance
            tp = price + tp_distance if tp_distance > 0 else 0.0
        else:
            price, otype = tick.bid, mt5.ORDER_TYPE_SELL
            sl = price + sl_distance
            tp = price - tp_distance if tp_distance > 0 else 0.0
        req = {
            "action": mt5.TRADE_ACTION_DEAL, "symbol": symbol, "volume": float(lot),
            "type": otype, "price": price, "sl": round(sl, info.digits),
            "tp": round(tp, info.digits) if tp else 0.0,
            "deviation": CONFIG.bot.deviation, "magic": self.magic,
            "comment": comment, "type_time": mt5.ORDER_TIME_GTC,
        }
        res = self._send_checked(req, f"{direction} {symbol}")
        if res is not None:
            log.info(f"✅ {direction} {symbol} {lot} lot @ {getattr(res, 'price', price)} | "
                     f"SL {req['sl']}")
            return True
        return False

    # ── পুরোনো (legacy) কোডের সাথে সামঞ্জস্য: point-এ SL/TP ──
    def send_order(self, direction: str, lot: float, sl_points: float, tp_points: float,
                   symbol: str | None = None):
        symbol = symbol or CONFIG.data.symbol
        pt = self.point(symbol)
        return self.market_order(symbol, direction, lot, sl_points * pt, tp_points * pt,
                                 comment="hf_bot")

    def shutdown(self):
        if self.connected and self.mt5:
            self.mt5.shutdown()
            self.connected = False
            log.info("🔌 MT5 সংযোগ বন্ধ।")
