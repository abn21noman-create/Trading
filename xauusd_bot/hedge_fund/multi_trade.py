"""
🧪 MULTI-SYMBOL LIVE TRADER
===========================
একসাথে কয়েকটা instrument (XAUUSD, EURUSD, GBPUSD...) trade করে।
প্রতিটা symbol-এর জন্য আলাদা alpha model, কিন্তু একটাই ভাগ করা account ও
portfolio-level risk (মোট open trade ও মোট drawdown সীমা)।

settings.py-তে দিন:
    data.symbols = ("XAUUSDm", "EURUSDm", "GBPUSDm")

চালাতে:  python multi_trade.py
নিরাপত্তা: exec.dry_run = True রেখে আগে test করুন।
"""
import os as _os, sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import legacy_guard as _lg
_lg.check(_os.path.basename(__file__))

import time
from datetime import datetime

from settings import CONFIG
from data.feed import get_bars_for_symbol
from features.engineering import build_features
from alpha.model import AlphaModel
from risk.manager import RiskManager
from portfolio.construction import build_order
from costs.transaction import expected_edge_covers_cost
from execution.broker import Broker
from execution.position_manager import manage_open_positions
from execution.trade_tracker import TradeTracker
from risk.filters import all_filters_ok, NewsGuard, DayGuard
from utils.notifier import send as tg_send
from utils.journal import log_event
from utils.logger import get_logger

log = get_logger("multi")


class SymbolEngine:
    """একটা symbol-এর নিজস্ব model ও state।"""
    def __init__(self, symbol: str):
        self.symbol = symbol
        self.alpha = AlphaModel()
        self.last_bar = None
        self.last_retrain = datetime.now()
        self.ready = False

    def warmup(self):
        df = get_bars_for_symbol(self.symbol)
        self.alpha.fit(build_features(df))
        self.ready = True
        log.info(f"[{self.symbol}] alpha প্রস্তুত।")


def main():
    symbols = list(CONFIG.data.symbols)
    print("=" * 62)
    print("   🏦 MULTI-SYMBOL HEDGE-FUND TRADER")
    print("   Mode:", "🧪 DRY_RUN" if CONFIG.exec.dry_run else "🔴 LIVE")
    print("   Symbols:", ", ".join(symbols), "| TF:", CONFIG.data.timeframe)
    print("=" * 62)

    broker = Broker()
    broker.connect()
    equity = broker.equity()
    rm = RiskManager(equity)

    engines = [SymbolEngine(s) for s in symbols]
    for e in engines:
        e.warmup()
    news_guard = NewsGuard()
    day_guard = DayGuard()
    trackers = {s: TradeTracker() for s in symbols}
    tg_send(f"🏦 <b>Multi-Symbol Trader চালু</b>\n"
            f"{', '.join(symbols)} | {CONFIG.data.timeframe}")

    try:
        while True:
            equity = broker.equity()
            rm.update_equity(equity)

            # portfolio-level: মোট কয়টা trade খোলা
            total_open = broker.open_trades()

            for e in engines:
                CONFIG.data.symbol = e.symbol     # broker/order এই symbol ধরবে
                df = get_bars_for_symbol(e.symbol)
                feat = build_features(df)

                # প্রতি ৬ ঘণ্টায় retrain
                if (datetime.now() - e.last_retrain).total_seconds() > 6 * 3600:
                    e.alpha.fit(feat)
                    e.last_retrain = datetime.now()

                sig = e.alpha.generate(feat)
                row = sig.iloc[-1]
                new_bar = row["time"] != e.last_bar

                # trailing/break-even + close-tracking প্রতি symbol-এ
                manage_open_positions(broker, max(0.10, float(row["atr"])))
                trackers[e.symbol].poll(broker, day_guard,
                                        float(row.get("alpha_score", 0)))

                if new_bar:
                    e.last_bar = row["time"]
                    log.info(f"[{e.symbol}] 🕯️ {row['close']:.4f} "
                             f"| sig={row['signal']} | score={row['alpha_score']:+.2f} "
                             f"| open={total_open} | eq={equity:.0f}")

                    if row["signal"] in ("BUY", "SELL"):
                        # Gold filters: session + spread + news + two-loss
                        fok, freason = all_filters_ok(broker, news_guard, day_guard)
                        if not fok:
                            log.info(f"[{e.symbol}] 🛡️ {freason}")
                            continue
                        decision = rm.evaluate(equity, total_open)
                        if not decision.allow_trade:
                            log.info(f"[{e.symbol}] ⚠️ {decision.reason}")
                            continue
                        atr_price = max(0.0001, float(row["atr"]))
                        if not expected_edge_covers_cost(
                                row["alpha_score"], atr_price,
                                CONFIG.risk.atr_tp_mult, CONFIG.exec.lot_min):
                            continue
                        order = build_order(row["signal"], equity, atr_price,
                                            decision.size_multiplier)
                        pt = broker.point()
                        ok = broker.send_order(order.direction, order.lot,
                                               order.sl_price / pt,
                                               order.tp_price / pt)
                        if ok:
                            total_open += 1
                            day_guard.on_trade_opened()
                            log_event("OPEN", order.direction, order.lot,
                                      row["close"], order.sl_price, order.tp_price,
                                      row["alpha_score"], equity,
                                      note=f"{e.symbol} {order.reason}")
                            if CONFIG.notify.notify_trades:
                                tg_send(f"📈 <b>{order.direction} {e.symbol}</b>\n"
                                        f"Lot {order.lot} @ {row['close']:.4f}")

            time.sleep(CONFIG.exec.check_every_seconds)

    except KeyboardInterrupt:
        log.info("⏹️ বন্ধ (Ctrl+C)।")
    finally:
        broker.shutdown()


if __name__ == "__main__":
    main()
