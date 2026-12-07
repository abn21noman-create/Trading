"""
🚀 UNIFIED TRADING ENGINE
=========================
একটাই engine — dashboard থেকে যেসব pair select করবেন সেগুলোই trade হবে
(১টা=১টা, ৩টা=৩টা), আর সব pair-এর live market analysis dashboard-এ লেখে।

- control_state.json পড়ে: কোন pair trade হবে, paused কিনা, close_all
- প্রতিটা selected pair-এ: alpha → filters → risk → order (profit-এ auto close)
- watchlist-এর সব pair-এর analysis (up/down, কত$, কত ঘণ্টা, সম্ভাবনা) লেখে
- live_status.json-এ সব লেখে যা dashboard দেখায়

চালাতে:  python engine.py   (বা python run_all.py → সব একসাথে)
"""
import os as _os, sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import legacy_guard as _lg
_lg.check(_os.path.basename(__file__))

import time
from datetime import datetime, timezone

from settings import CONFIG
from data.feed import get_bars_for_symbol
from features.engineering import build_features
from alpha.model import AlphaModel
from alpha.market_analysis import analyze
from risk.manager import RiskManager
from risk.filters import all_filters_ok, NewsGuard, DayGuard
from portfolio.construction import build_order
from costs.transaction import expected_edge_covers_cost
from execution.broker import Broker
from execution.position_manager import manage_open_positions
from execution.trade_tracker import TradeTracker
from utils.notifier import send as tg_send
from utils.journal import log_event
from utils.logger import get_logger
import runtime_state as rs

log = get_logger("engine")


class PairEngine:
    """প্রতিটা symbol-এর নিজস্ব alpha model + state।"""
    def __init__(self, symbol):
        self.symbol = symbol
        self.alpha = AlphaModel()
        self.last_bar = None
        self.last_retrain = datetime.now()
        self.tracker = TradeTracker()
        self.ready = False
        self.last_sig = None

    def warmup(self):
        try:
            df = get_bars_for_symbol(self.symbol)
            self.alpha.fit(build_features(df))
            self.ready = True
            log.info(f"[{self.symbol}] alpha প্রস্তুত।")
        except Exception as e:
            log.warning(f"[{self.symbol}] warmup ব্যর্থ: {e}")

    def step(self, broker, rm, news_guard, day_guard, total_open, equity,
             do_trade: bool):
        """এক pair-এর এক ধাপ। ফেরত: (analysis dict, কি trade হলো)।"""
        try:
            df = get_bars_for_symbol(self.symbol)
        except Exception as e:
            return {"symbol": self.symbol, "error": str(e)}, False
        feat = build_features(df)

        # প্রতি ৬ ঘণ্টায় retrain
        if (datetime.now() - self.last_retrain).total_seconds() > 6 * 3600:
            self.alpha.fit(feat)
            self.last_retrain = datetime.now()

        sig = self.alpha.generate(feat)
        self.last_sig = sig
        row = sig.iloc[-1]
        analysis = analyze(self.symbol, sig)
        analysis["trading"] = do_trade

        # trailing/break-even/partial + close-track (এই symbol-এ)
        CONFIG.data.symbol = self.symbol
        manage_open_positions(broker, max(0.0001, float(row["atr"])))
        self.tracker.poll(broker, day_guard, float(row.get("alpha_score", 0)))

        traded = False
        new_bar = row["time"] != self.last_bar
        if new_bar:
            self.last_bar = row["time"]
            if do_trade and row["signal"] in ("BUY", "SELL"):
                fok, freason = all_filters_ok(broker, news_guard, day_guard)
                if not fok:
                    analysis["blocked"] = freason
                else:
                    decision = rm.evaluate(equity, total_open)
                    if decision.allow_trade:
                        atr_price = max(0.0001, float(row["atr"]))
                        if expected_edge_covers_cost(row["alpha_score"], atr_price,
                                                     CONFIG.risk.atr_tp_mult,
                                                     CONFIG.exec.lot_min):
                            order = build_order(row["signal"], equity, atr_price,
                                                decision.size_multiplier)
                            pt = broker.point()
                            ok = broker.send_order(order.direction, order.lot,
                                                   order.sl_price / pt,
                                                   order.tp_price / pt)
                            if ok:
                                traded = True
                                day_guard.on_trade_opened()
                                log_event("OPEN", order.direction, order.lot,
                                          row["close"], order.sl_price,
                                          order.tp_price, row["alpha_score"],
                                          equity, note=f"{self.symbol}")
                                if CONFIG.notify.notify_trades:
                                    tg_send(f"📈 <b>{order.direction} {self.symbol}</b>\n"
                                            f"Lot {order.lot} @ {row['close']:.2f}\n"
                                            f"🎯 {analysis['direction']} "
                                            f"({analysis['probability']}%)")
        return analysis, traded


def main():
    print("=" * 62)
    print("   UNIFIED MULTI-PAIR TRADING ENGINE")
    print("   Mode:", "DRY_RUN" if CONFIG.exec.dry_run else "LIVE")
    print("=" * 62)

    broker = Broker()
    broker.connect()
    equity = broker.equity()
    rm = RiskManager(equity)
    news_guard = NewsGuard()
    day_guard = DayGuard()

    # watchlist = সব pair (analysis-এর জন্য); trade = control থেকে selected
    watchlist = list(CONFIG.data.symbols)
    engines = {s: PairEngine(s) for s in watchlist}
    for e in engines.values():
        e.warmup()

    tg_send(f"🚀 <b>Unified Engine চালু</b>\nWatchlist: {len(watchlist)} pairs\n"
            f"Mode: {'🧪 DRY_RUN' if CONFIG.exec.dry_run else '🔴 LIVE'}")
    rs.update_control()  # default control নিশ্চিত

    try:
        while True:
            ctrl = rs.load_control()
            if ctrl.get("stop"):
                log.info("Stop request received — engine stopping.")
                break
            selected = ctrl.get("selected_pairs", [])
            paused = ctrl.get("paused", False)

            equity = broker.equity()
            rm.update_equity(equity)
            total_open = broker.open_trades()

            if ctrl.get("close_all"):
                broker.close_all()
                rs.update_control(close_all=False)
                tg_send("All trades closed (dashboard command).")

            analyses = []
            for sym, eng in engines.items():
                if not eng.ready:
                    eng.warmup()
                    continue
                do_trade = (sym in selected) and (not paused)
                analysis, _ = eng.step(broker, rm, news_guard, day_guard,
                                       total_open, equity, do_trade)
                analyses.append(analysis)

            # dashboard-এর জন্য status লিখি
            rs.save_status({
                "updated": datetime.now(timezone.utc).isoformat(),
                "mode": "DRY_RUN" if CONFIG.exec.dry_run else "LIVE",
                "paused": paused,
                "equity": round(equity, 2),
                "open_trades": total_open,
                "selected_pairs": selected,
                "watchlist": watchlist,
                "analyses": analyses,
            })

            sel_str = ",".join(selected) if selected else "(কোনোটা select করা নেই)"
            log.info(f"eq=${equity:.0f} | open={total_open} | trading: {sel_str}")
            time.sleep(CONFIG.exec.check_every_seconds)

    except KeyboardInterrupt:
        log.info("Stopped (Ctrl+C).")
    finally:
        broker.shutdown()


if __name__ == "__main__":
    main()
