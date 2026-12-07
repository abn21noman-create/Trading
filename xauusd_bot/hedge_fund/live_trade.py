"""
LIVE ORCHESTRATOR
=================
পুরো হেজ ফান্ড pipeline একসাথে চালায় (live/demo):
  Data -> Features -> Alpha -> Risk -> Portfolio -> Execution
প্রতি candle-এ একবার সিদ্ধান্ত নেয়, SL/TP দিয়ে trade অটো ক্লোজ হয় (broker side)।

চালাতে:  python live_trade.py
নিরাপত্তা: settings.py-তে exec.dry_run = True রেখে আগে test করুন।
"""
import os as _os, sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import legacy_guard as _lg
_lg.check(_os.path.basename(__file__))

import time
from datetime import datetime

from settings import CONFIG
from data.feed import get_bars
from features.engineering import build_features
from alpha.model import AlphaModel
from risk.manager import RiskManager
from portfolio.construction import build_order
from costs.transaction import expected_edge_covers_cost
from execution.broker import Broker
from execution.position_manager import manage_open_positions
from execution.trade_tracker import TradeTracker
from utils.telegram_control import ControlState, start_listener
from utils.weekly_report import send_weekly
from alpha.sentiment import SentimentFilter
from alpha.correlation import correlation_ok
from risk.filters import all_filters_ok, NewsGuard, DayGuard
from utils.notifier import send as tg_send
from utils.journal import log_event
from utils.logger import get_logger

log = get_logger("live")


def fetch_headlines() -> list[str]:
    """আসল-সময়ের RSS headline (gold/USD/fed)। ব্যর্থ হলে খালি list।"""
    try:
        from utils.news_feed import fetch_headlines as _rss
        return _rss()
    except Exception:
        return []


def banner():
    print("=" * 62)
    print("   🏦 HEDGE-FUND STYLE XAUUSD TRADING SYSTEM")
    print("   Mode:", "🧪 DRY_RUN (paper)" if CONFIG.exec.dry_run else "🔴 LIVE")
    print("   Symbol:", CONFIG.data.symbol, "| TF:", CONFIG.data.timeframe)
    print("=" * 62)


def main():
    banner()
    # best_params.json থাকলে optimized parameter লোড
    try:
        from run_optimize import apply_best_params
        apply_best_params()
    except Exception:
        pass
    broker = Broker()
    broker.connect()                       # না হলে DRY_RUN/paper-এ চলবে

    equity = broker.equity()
    rm = RiskManager(equity)
    alpha = AlphaModel()
    sentiment = SentimentFilter()
    news_guard = NewsGuard()
    day_guard = DayGuard()
    tracker = TradeTracker()

    # প্রথমবার ইতিহাস দিয়ে ML train (আসল data first)
    df = get_bars()
    feat = build_features(df)
    alpha.fit(feat)
    log.info("Alpha model প্রস্তুত। লুপ শুরু...")
    mode = "🧪 DRY_RUN" if CONFIG.exec.dry_run else "🔴 LIVE"
    tg_send(f"🏦 <b>Trading System চালু</b>\nMode: {mode}\n"
            f"Symbol: {CONFIG.data.symbol} | TF: {CONFIG.data.timeframe}")

    # Telegram command control (ফোন থেকে /status /pause /closeall ইত্যাদি)
    ctrl = ControlState()
    start_listener(ctrl)

    last_bar_time = None
    last_retrain = datetime.now()
    last_reopt = datetime.now()
    last_weekly = datetime.now()

    try:
        while True:
            df = get_bars()
            feat = build_features(df)

            # প্রতি ~৬ ঘণ্টায় ML/RL retrain (concept drift মোকাবিলা)
            if (datetime.now() - last_retrain).total_seconds() > 6 * 3600:
                alpha.fit(feat)
                last_retrain = datetime.now()
                log.info("🔄 ML/RL model retrained (drift মোকাবিলায়)।")

            # প্রতি N দিনে নিজে re-optimize (বাজার বদলালে adapt)
            reopt_days = CONFIG.exec.auto_reoptimize_days
            if reopt_days > 0 and \
               (datetime.now() - last_reopt).total_seconds() > reopt_days * 86400:
                last_reopt = datetime.now()
                log.info("🔧 auto re-optimization চলছে (background)...")
                try:
                    import subprocess, sys as _sys
                    subprocess.Popen([_sys.executable, "run_optimize.py", "--n=60"])
                    tg_send("🔧 <b>Auto re-optimization</b> শুরু হলো "
                            "(বাজারের সাথে adapt করতে)।")
                except Exception as _e:
                    log.warning(f"re-optimize skip: {_e}")

            sig = alpha.generate(feat)
            row = sig.iloc[-1]
            bar_time = row["time"]
            new_bar = bar_time != last_bar_time

            equity = broker.equity()
            rm.update_equity(equity)
            open_n = broker.open_trades()

            # ---- Telegram command control ----
            ctrl.equity = equity
            ctrl.open_trades = open_n
            ctrl.last_signal = row["signal"]
            ctrl.last_price = float(row["close"])
            if ctrl.stop:
                log.info("🛑 Telegram /stop — bot বন্ধ হচ্ছে।")
                tg_send("🛑 Bot বন্ধ করা হলো (Telegram command)।")
                break
            if ctrl.close_all_requested:
                broker.close_all()
                ctrl.close_all_requested = False
                tg_send("🔻 সব trade ক্লোজ করা হলো (Telegram command)।")

            # খোলা trade-এ break-even + trailing stop + partial TP (লাভ lock)
            manage_open_positions(broker, max(0.10, float(row["atr"])))
            # ক্লোজ হওয়া trade detect -> P&L journal + two-loss rule + alert
            tracker.poll(broker, day_guard, float(row.get("alpha_score", 0)))

            # সাপ্তাহিক performance report (Telegram)
            if (datetime.now() - last_weekly).total_seconds() > 7 * 86400:
                last_weekly = datetime.now()
                try:
                    send_weekly()
                except Exception:
                    pass

            msg = (f"price={row['close']:.2f} | signal={row['signal']} "
                   f"| score={row['alpha_score']:+.2f} | open={open_n} "
                   f"| eq={equity:.2f}")
            if new_bar:
                log.info("🕯️ নতুন bar | " + msg)
                last_bar_time = bar_time
            else:
                log.info(msg)

            # প্রতি নতুন bar-এ একবারই trade সিদ্ধান্ত
            if new_bar and row["signal"] in ("BUY", "SELL") and not ctrl.paused:
                # ---- Gold filters: session + spread + news + two-loss ----
                filt_ok, filt_reason = all_filters_ok(broker, news_guard, day_guard)
                # ---- News sentiment shield (খারাপ খবরে trade বন্ধ) ----
                sent_ok, sent_score, sent_reason = sentiment.allow_trade(
                    fetch_headlines(), row["signal"])
                # ---- Intermarket correlation (gold vs DXY) ----
                corr_ok, corr_reason = correlation_ok(row["signal"], feat["close"])

                if not filt_ok:
                    log.info("🛡️ " + filt_reason)
                    decision = None
                elif not sent_ok:
                    log.info("📰 " + sent_reason)
                    if CONFIG.notify.notify_risk:
                        tg_send(f"📰 <b>News Shield</b>\n{sent_reason}")
                    decision = None
                elif not corr_ok:
                    log.info("🔗 " + corr_reason)
                    decision = None
                else:
                    decision = rm.evaluate(equity, open_n)

                if decision is None:
                    pass  # sentiment-এ আটকে গেছে
                elif not decision.allow_trade:
                    log.info("⚠️ Risk: " + decision.reason)
                    if CONFIG.notify.notify_risk and "🛑" in decision.reason:
                        tg_send(f"⚠️ <b>Risk Stop</b>\n{decision.reason}")
                else:
                    atr_price = max(0.10, float(row["atr"]))   # ATR price এককে
                    if expected_edge_covers_cost(row["alpha_score"], atr_price,
                                                 CONFIG.risk.atr_tp_mult,
                                                 CONFIG.exec.lot_min):
                        order = build_order(row["signal"], equity, atr_price,
                                            decision.size_multiplier)
                        # SL/TP দূরত্ব (ডলার) -> points (MT5 order-এর জন্য)
                        pt = broker.point()
                        sl_points = order.sl_price / pt
                        tp_points = order.tp_price / pt
                        sent = broker.send_order(order.direction, order.lot,
                                                 sl_points, tp_points)
                        if sent:
                            day_guard.on_trade_opened()
                            log_event("OPEN", order.direction, order.lot,
                                      row["close"], order.sl_price, order.tp_price,
                                      row["alpha_score"], equity, order.reason)
                            if CONFIG.notify.notify_trades:
                                tg_send(
                                    f"📈 <b>{order.direction}</b> {CONFIG.data.symbol}\n"
                                    f"Lot: {order.lot} | Price: {row['close']:.2f}\n"
                                    f"SL: ${order.sl_price:.2f} | TP: ${order.tp_price:.2f}\n"
                                    f"Score: {row['alpha_score']:+.2f} | Eq: ${equity:.0f}")
                    else:
                        log.info("💸 expected edge খরচ কভার করে না — trade বাদ।")

            time.sleep(CONFIG.exec.check_every_seconds)

    except KeyboardInterrupt:
        log.info("⏹️ বন্ধ করা হলো (Ctrl+C)।")
    finally:
        broker.shutdown()


if __name__ == "__main__":
    main()
