"""
Execution Layer (OMS/EMS)
=========================
Order Management + Execution Management — target portfolio-কে বাস্তব order-এ
রূপান্তর করে MT5-তে পাঠায়, fill ট্র্যাক করে, SL/TP বসায়।

DRY_RUN = True হলে কোনো আসল order যায় না, শুধু লগ করে (paper trading)।
"""
from settings import CONFIG
from utils.logger import get_logger

log = get_logger("exec")


class Broker:
    def __init__(self):
        self.mt5 = None
        self.connected = False

    def connect(self) -> bool:
        try:
            import MetaTrader5 as mt5
        except ImportError:
            log.warning("MetaTrader5 library নেই — DRY_RUN/paper mode-এ চলবে।")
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
                return False
        acc = mt5.account_info()
        if acc is None:
            log.error("account_info নেই — MT5-এ login আছে কিনা দেখুন।")
            return False
        mt5.symbol_select(CONFIG.data.symbol, True)
        self.connected = True
        log.info(f"✅ Connected | {acc.login} | Balance {acc.balance} {acc.currency}")
        return True

    def equity(self) -> float:
        if not self.connected:
            return CONFIG.backtest.initial_capital
        acc = self.mt5.account_info()
        return acc.equity if acc else CONFIG.backtest.initial_capital

    def open_trades(self) -> int:
        if not self.connected:
            return 0
        pos = self.mt5.positions_get(symbol=CONFIG.data.symbol)
        if pos is None:
            return 0
        return sum(1 for p in pos if p.magic == CONFIG.exec.magic)

    def point(self) -> float:
        if not self.connected:
            return 0.01
        info = self.mt5.symbol_info(CONFIG.data.symbol)
        return info.point if info else 0.01

    def close_all(self) -> int:
        """এই বটের সব খোলা position ক্লোজ করে (Telegram /closeall-এর জন্য)।"""
        if CONFIG.exec.dry_run or not self.connected:
            log.info("🧪 [DRY_RUN] close_all অনুরোধ (আসল order নয়)।")
            return 0
        mt5 = self.mt5
        pos = mt5.positions_get(symbol=CONFIG.data.symbol)
        if not pos:
            return 0
        closed = 0
        for p in pos:
            if p.magic != CONFIG.exec.magic:
                continue
            tick = mt5.symbol_info_tick(CONFIG.data.symbol)
            is_buy = (p.type == mt5.ORDER_TYPE_BUY)
            price = tick.bid if is_buy else tick.ask
            req = {
                "action": mt5.TRADE_ACTION_DEAL, "symbol": CONFIG.data.symbol,
                "volume": p.volume,
                "type": mt5.ORDER_TYPE_SELL if is_buy else mt5.ORDER_TYPE_BUY,
                "position": p.ticket, "price": price,
                "deviation": CONFIG.exec.deviation, "magic": CONFIG.exec.magic,
                "comment": "close_all", "type_filling": mt5.ORDER_FILLING_IOC,
            }
            res = mt5.order_send(req)
            if res and res.retcode == mt5.TRADE_RETCODE_DONE:
                closed += 1
        log.info(f"🔻 close_all: {closed} trade বন্ধ।")
        return closed

    def send_order(self, direction: str, lot: float,
                   sl_points: float, tp_points: float):
        if CONFIG.exec.dry_run or not self.connected:
            log.info(f"🧪 [DRY_RUN] {direction} {lot} lot | "
                     f"SL {sl_points:.0f}p TP {tp_points:.0f}p")
            return True

        mt5 = self.mt5
        info = mt5.symbol_info(CONFIG.data.symbol)
        tick = mt5.symbol_info_tick(CONFIG.data.symbol)
        point = info.point
        if direction == "BUY":
            price = tick.ask
            sl = price - sl_points * point
            tp = price + tp_points * point
            otype = mt5.ORDER_TYPE_BUY
        else:
            price = tick.bid
            sl = price + sl_points * point
            tp = price - tp_points * point
            otype = mt5.ORDER_TYPE_SELL

        req = {
            "action": mt5.TRADE_ACTION_DEAL, "symbol": CONFIG.data.symbol,
            "volume": float(lot), "type": otype, "price": price,
            "sl": round(sl, info.digits), "tp": round(tp, info.digits),
            "deviation": CONFIG.exec.deviation, "magic": CONFIG.exec.magic,
            "comment": "hf_bot", "type_time": mt5.ORDER_TIME_GTC,
            "type_filling": mt5.ORDER_FILLING_IOC,
        }
        result = mt5.order_send(req)
        if result is None or result.retcode != mt5.TRADE_RETCODE_DONE:
            req["type_filling"] = mt5.ORDER_FILLING_FOK
            result = mt5.order_send(req)
        if result and result.retcode == mt5.TRADE_RETCODE_DONE:
            log.info(f"✅ {direction} {lot} lot @ {price} | SL {req['sl']} TP {req['tp']}")
            return True

        err_name = None
        if result is not None:
            err_name = next((name for name in dir(mt5)
                             if name.startswith("TRADE_RETCODE_")
                             and getattr(mt5, name) == result.retcode), None)
        log.error(f"❌ Order ব্যর্থ: {getattr(result, 'retcode', None)}"
                  f"{(' (' + err_name + ')') if err_name else ''} {mt5.last_error()}")
        return False

    def shutdown(self):
        if self.connected and self.mt5:
            self.mt5.shutdown()
            log.info("🔌 MT5 সংযোগ বন্ধ।")
