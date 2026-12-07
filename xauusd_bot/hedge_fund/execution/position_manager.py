"""
Position Manager (Break-even + Trailing Stop)
=============================================
খোলা trade-এর লাভ রক্ষা করে — আপনার "profit-এ auto close" চাওয়ার উন্নত রূপ:

  - Break-even: কিছুটা লাভ হলে SL-কে entry দামে এনে দেয় => আর লস হবে না।
  - Trailing stop: দাম লাভের দিকে এগোলে SL পিছু পিছু ওঠে => লাভ lock,
    দাম ঘুরে গেলে লাভেই বের হয়ে যায়।

শুধু live (MT5 connected) mode-এ কাজ করে; DRY_RUN-এ skip।
"""
from settings import CONFIG
from utils.logger import get_logger

log = get_logger("posmgr")

# কোন ticket-এ ইতিমধ্যে partial নেওয়া হয়েছে তা মনে রাখি (একবারই নেবে)
_partial_done = set()


def _do_partial_tp(broker, p, profit_dist, atr_price, is_buy, info):
    """+partial_tp_at_atr লাভে position-এর অংশ ক্লোজ করে (একবার)।"""
    e = CONFIG.exec
    if not e.use_partial_tp or p.ticket in _partial_done:
        return
    if profit_dist < e.partial_tp_at_atr * atr_price:
        return
    mt5 = broker.mt5
    # কত volume ক্লোজ করব (lot step মেনে)
    vol = round(p.volume * e.partial_close_pct, 2)
    step = getattr(info, "volume_step", 0.01) or 0.01
    vol = max(step, round(round(vol / step) * step, 2))
    if vol >= p.volume:        # পুরোটা হয়ে গেলে partial নয়
        return
    tick = mt5.symbol_info_tick(CONFIG.data.symbol)
    price = tick.bid if is_buy else tick.ask
    req = {
        "action": mt5.TRADE_ACTION_DEAL, "symbol": CONFIG.data.symbol,
        "volume": vol,
        "type": mt5.ORDER_TYPE_SELL if is_buy else mt5.ORDER_TYPE_BUY,
        "position": p.ticket, "price": price,
        "deviation": e.deviation, "magic": e.magic,
        "comment": "partial_tp", "type_filling": mt5.ORDER_FILLING_IOC,
    }
    res = mt5.order_send(req)
    if res and res.retcode == mt5.TRADE_RETCODE_DONE:
        _partial_done.add(p.ticket)
        log.info(f"🎯 Partial TP: ticket={p.ticket} {vol} lot ক্লোজ "
                 f"(বাকিটা trail হবে)।")
        try:
            from utils.notifier import send as tg_send
            if CONFIG.notify.notify_trades:
                tg_send(f"🎯 <b>Partial TP</b> {vol} lot ক্লোজ\n"
                        f"বাকি position trail হচ্ছে (লাভ lock)।")
        except Exception:
            pass


def manage_open_positions(broker, atr_price: float):
    """
    broker: execution.broker.Broker instance (connected)
    atr_price: বর্তমান ATR (ডলার এককে)
    """
    e = CONFIG.exec
    if e.dry_run or not getattr(broker, "connected", False):
        return
    mt5 = broker.mt5
    info = mt5.symbol_info(CONFIG.data.symbol)
    tick = mt5.symbol_info_tick(CONFIG.data.symbol)
    if info is None or tick is None:
        return
    digits = info.digits

    positions = mt5.positions_get(symbol=CONFIG.data.symbol)
    if not positions:
        return

    for p in positions:
        if p.magic != e.magic:
            continue
        is_buy = (p.type == mt5.ORDER_TYPE_BUY)
        cur = tick.bid if is_buy else tick.ask
        entry = p.price_open
        profit_dist = (cur - entry) if is_buy else (entry - cur)
        if profit_dist <= 0:
            continue  # লাভে না থাকলে কিছু করার নেই

        # Partial TP: লাভের অংশ আগে তুলে নেওয়া (consistency বাড়ায়)
        _do_partial_tp(broker, p, profit_dist, atr_price, is_buy, info)

        new_sl = None

        # ---- Break-even: +breakeven_at_atr লাভ হলে SL -> entry ----
        if e.use_breakeven and profit_dist >= e.breakeven_at_atr * atr_price:
            be = entry + (1 if is_buy else -1) * (info.point * 2)  # সামান্য বাফার
            if is_buy and (p.sl == 0 or p.sl < be):
                new_sl = be
            elif (not is_buy) and (p.sl == 0 or p.sl > be):
                new_sl = be

        # ---- Trailing: দাম থেকে trailing_atr পিছনে SL টানি ----
        if e.use_trailing and profit_dist >= e.trailing_atr * atr_price:
            trail = cur - (1 if is_buy else -1) * e.trailing_atr * atr_price
            if is_buy and (new_sl is None or trail > new_sl) and \
               (p.sl == 0 or trail > p.sl):
                new_sl = trail
            elif (not is_buy) and (new_sl is None or trail < new_sl) and \
                 (p.sl == 0 or trail < p.sl):
                new_sl = trail

        if new_sl is not None:
            req = {
                "action": mt5.TRADE_ACTION_SLTP,
                "symbol": CONFIG.data.symbol,
                "position": p.ticket,
                "sl": round(new_sl, digits),
                "tp": p.tp,
            }
            res = mt5.order_send(req)
            if res and res.retcode == mt5.TRADE_RETCODE_DONE:
                log.info(f"🔒 SL আপডেট (profit lock) ticket={p.ticket} "
                         f"-> {round(new_sl, digits)}")
