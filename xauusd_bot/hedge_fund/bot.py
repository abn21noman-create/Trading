"""
⭐ BOT v2 — একমাত্র live/demo entry point
=========================================
    python bot.py            (ডিফল্ট: DRY_RUN paper mode)
    python bot.py --once     (একবার সব symbol যাচাই করে বেরিয়ে যায় — test)

কী করে (প্রতি symbol-এ, প্রতিটা নতুন **বন্ধ** bar-এ একবার):
  1. strategy/trend.py — সহজ trend নিয়ম (backtest-এ যে কোড, live-এও হুবহু একই)
  2. খোলা position থাকলে: exit signal => ক্লোজ; নাহলে ATR trailing stop টাইট করা
  3. position না থাকলে + সব gate পাস => risk-based lot (per-symbol spec) দিয়ে order

নিরাপত্তা (আগের bot-এর সব 🔴 সমস্যার সমাধান):
  🔒 শুধু DEMO account (require_demo) · ডিফল্ট DRY_RUN · lock file (একসাথে ২টা নয়)
  📏 per-symbol contract size / tick value দিয়ে lot · min lot-এ বেশি ঝুঁকি হলে skip
  🧮 সব symbol মিলিয়ে মোট open সীমা · এক symbol-এ ১টা position · দিনে ৩টা trade
  📉 daily loss 2% · peak থেকে 10% DD => halt (bot_state.json-এ মনে থাকে)
  ✌️ পরপর ২ লস => সেদিন বন্ধ · spread/news filter fail-closed
  📱 Telegram শুধু .env-এর TELEGRAM_CHAT_ID থেকে command মানে
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from settings import CONFIG  # noqa: E402
from instruments import offline_spec, live_spec, account_type  # noqa: E402
from risk.sizing import size_position  # noqa: E402
from strategy.trend import (StrategyParams, DEFAULT_PARAMS, PARAM_GRID,  # noqa: E402
                            latest_decision, resample_closed)
from execution.broker import Broker  # noqa: E402
from utils.logger import get_logger  # noqa: E402
from utils.notifier import send as tg_send  # noqa: E402

log = get_logger("bot")
B = CONFIG.bot
STRATEGY_FILE = os.path.join(HERE, "strategy_config.json")


# ═════════════════════════ helpers: lock / state ═════════════════════════
class HeartbeatLock:
    """
    একসাথে দুটো bot (বা পুরোনো engine + নতুন bot) চললে একই account-এ দ্বিগুণ
    trade হয়। lock file-এ প্রতি লুপে সময় লিখি; ১২০ সেকেন্ডের বেশি পুরোনো হলে
    stale ধরে নিই (crash-এর পর আটকে থাকে না)। Windows-এও নিরাপদ (os.kill নেই)।
    """
    STALE_SEC = 120

    def __init__(self, path):
        self.path = path
        self.owned = False

    def acquire(self) -> bool:
        if os.path.exists(self.path):
            age = time.time() - os.path.getmtime(self.path)
            if age < self.STALE_SEC:
                return False
            log.warning("পুরোনো (stale) lock পাওয়া গেছে — নিয়ে নিচ্ছি।")
        self.beat()
        self.owned = True
        return True

    def beat(self):
        with open(self.path, "w", encoding="utf-8") as f:
            f.write(f"{os.getpid()} {datetime.now(timezone.utc).isoformat()}")

    def release(self):
        if self.owned and os.path.exists(self.path):
            try:
                os.remove(self.path)
            except OSError:
                pass


def load_state(path) -> dict:
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_state(path, st: dict):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(st, f, indent=2, default=str)
    os.replace(tmp, path)


def _mk_params(d: dict) -> StrategyParams:
    return StrategyParams(**{k: v for k, v in d.items() if k in StrategyParams.__dataclass_fields__})


def load_strategy_config() -> tuple[StrategyParams, dict]:
    """
    strategy_config.json (learning/learn.py লেখে):
      {"default": {...}, "per_symbol": {"XAUUSDm": {...}}}
    না থাকলে DEFAULT_PARAMS। return: (default, {symbol: params})
    """
    if not os.path.exists(STRATEGY_FILE):
        return DEFAULT_PARAMS, {}
    try:
        with open(STRATEGY_FILE, encoding="utf-8") as f:
            d = json.load(f)
        if "default" in d or "per_symbol" in d:
            default = _mk_params(d["default"]) if d.get("default") else DEFAULT_PARAMS
            per = {s: _mk_params(p) for s, p in (d.get("per_symbol") or {}).items()}
        else:                                   # পুরোনো flat format
            default, per = _mk_params(d), {}
        return default, per
    except Exception as e:
        log.error(f"strategy_config.json ভুল ({e}) — DEFAULT ব্যবহার।")
        return DEFAULT_PARAMS, {}


# ═════════════════════════ news filter (fail-closed) ═════════════════════════
class NewsFilter:
    def __init__(self):
        self.events = []
        self.loaded_day = None
        self.path = os.path.join(HERE, "data", "news_events.csv")

    def refresh(self, now):
        if self.loaded_day == now.date():
            return
        self.loaded_day = now.date()
        try:  # দিনে একবার নতুন calendar নামানোর চেষ্টা (ব্যর্থ হলে পুরোনোটাই)
            subprocess.run([sys.executable, os.path.join("data", "news_download.py")],
                           cwd=HERE, timeout=60, capture_output=True)
        except Exception as e:
            log.warning(f"news download ব্যর্থ: {e}")
        self.events = []
        try:
            import csv
            with open(self.path, encoding="utf-8") as fp:
                for row in csv.DictReader(fp):
                    t = datetime.fromisoformat(row["time_utc"])
                    if t.tzinfo is None:
                        t = t.replace(tzinfo=timezone.utc)
                    self.events.append((t, row.get("impact", "high").lower(),
                                        row.get("title", "")))
        except Exception as e:
            log.warning(f"news calendar পড়া যায়নি: {e}")

    def ok(self, now) -> tuple[bool, str]:
        self.refresh(now)
        future = [e for e in self.events if e[0] >= now - timedelta(hours=1)]
        if not future:
            if B.news_fail_closed and now.weekday() < 5 and (
                    12 <= now.hour < 15 or (now.weekday() == 2 and 18 <= now.hour < 20)):
                return False, "📰 calendar পুরোনো — US-data সময়ে সাবধানে বন্ধ (fail-closed)"
            return True, ""
        win = timedelta(minutes=B.news_block_minutes)
        for t, imp, title in future:
            if imp == "high" and abs((t - now).total_seconds()) <= win.total_seconds():
                return False, f"📰 news blackout: {title}"
        return True, ""


# ═════════════════════════ order books (live / paper) ═════════════════════════
class LiveBook:
    """আসল MT5 (demo) position।"""
    def __init__(self, broker: Broker):
        self.b = broker

    def positions(self, symbol=None):
        out = []
        for p in self.b.positions(symbol):
            out.append({"ticket": p.ticket, "symbol": p.symbol,
                        "dir": 1 if p.type == self.b.mt5.ORDER_TYPE_BUY else -1,
                        "lot": p.volume, "entry": p.price_open, "sl": p.sl, "_raw": p})
        return out

    def open(self, symbol, d, lot, sl_dist, price_hint):
        return self.b.market_order(symbol, "BUY" if d > 0 else "SELL", lot, sl_dist)

    def close(self, pos, why):
        return self.b._close_position(pos["_raw"], why)

    def modify_sl(self, pos, sl):
        return self.b.modify_sl(pos["_raw"], sl)

    def closed_pnl(self, ticket):
        try:
            deals = self.b.mt5.history_deals_get(position=ticket)
            if not deals:
                return None
            return float(sum(d.profit + getattr(d, "commission", 0) + getattr(d, "swap", 0)
                             for d in deals))
        except Exception:
            return None


class PaperBook:
    """DRY_RUN: virtual position — backtest-এর একই নিয়মে (bar high/low দিয়ে stop)।"""
    def __init__(self, state: dict, equity0: float):
        self.st = state.setdefault("paper", {"cash": equity0, "positions": [], "next": 1,
                                             "closed": {}})

    def positions(self, symbol=None):
        return [p for p in self.st["positions"] if symbol is None or p["symbol"] == symbol]

    def equity(self, marks: dict) -> float:
        eq = self.st["cash"]
        for p in self.st["positions"]:
            px = marks.get(p["symbol"], p["entry"])
            eq += p["dir"] * (px - p["entry"]) * p["usdpp"] * p["lot"]
        return eq

    def open(self, symbol, d, lot, sl_dist, price_hint):
        spec = offline_spec(symbol)
        from instruments import usd_per_price_unit_per_lot
        usdpp = usd_per_price_unit_per_lot(spec, price_hint)
        entry = price_hint + d * (spec.spread / 2 + spec.slippage)
        t = self.st["next"]; self.st["next"] += 1
        self.st["positions"].append({"ticket": t, "symbol": symbol, "dir": d, "lot": lot,
                                     "entry": entry, "sl": entry - d * sl_dist,
                                     "usdpp": usdpp})
        log.info(f"🧪 [PAPER] {'BUY' if d > 0 else 'SELL'} {symbol} {lot} lot @ {entry:.5g} "
                 f"SL {entry - d * sl_dist:.5g}")
        return True

    def _close_at(self, pos, px, why):
        spec = offline_spec(pos["symbol"])
        fill = px - pos["dir"] * (spec.spread / 2 + spec.slippage)
        pnl = pos["dir"] * (fill - pos["entry"]) * pos["usdpp"] * pos["lot"]
        self.st["cash"] += pnl
        self.st["positions"] = [p for p in self.st["positions"] if p["ticket"] != pos["ticket"]]
        self.st["closed"][str(pos["ticket"])] = pnl
        log.info(f"🧪 [PAPER] close {pos['symbol']} #{pos['ticket']} ({why}) P&L ${pnl:.2f}")
        return True

    def close(self, pos, why):
        return self._close_at(pos, pos.get("_mark", pos["entry"]), why)

    def modify_sl(self, pos, sl):
        for p in self.st["positions"]:
            if p["ticket"] == pos["ticket"]:
                p["sl"] = sl
        return True

    def check_stops(self, symbol, bar):
        """নতুন বন্ধ bar-এ stop ছুঁয়েছে কিনা (gap হলে open দামে)।"""
        for p in list(self.positions(symbol)):
            if p["dir"] > 0 and bar["low"] <= p["sl"]:
                self._close_at(p, min(bar["open"], p["sl"]), "stop")
            elif p["dir"] < 0 and bar["high"] >= p["sl"]:
                self._close_at(p, max(bar["open"], p["sl"]), "stop")

    def closed_pnl(self, ticket):
        return self.st["closed"].get(str(ticket))


# ═════════════════════════ the bot ═════════════════════════
class Bot:
    def __init__(self):
        self.params, self.per_symbol = load_strategy_config()
        self.shadow = None
        self.learning_snapshot = {}                # dashboard/status-এ শেখার অগ্রগতি
        if B.shadow_learning:
            from learning.shadow import ShadowLearner
            self.shadow = ShadowLearner(max_trades_per_day=B.max_trades_per_day)
        self._bars_cache = {}
        self._df_store = {}
        # paper ও demo-র state আলাদা ফাইলে (mode বদলালে peak equity গুলিয়ে না যায়)
        base, ext = os.path.splitext(B.state_file)
        mode = "paper" if CONFIG.exec.dry_run else "demo"
        self.state_path = os.path.join(HERE, f"{base}_{mode}{ext}")
        self.state = load_state(self.state_path)
        self.broker = Broker(magic=B.magic, require_demo=B.require_demo)
        self.news = NewsFilter()
        self.last_bar = {}            # symbol -> শেষ প্রক্রিয়াকৃত bar time
        self.analyses = {}
        self.ctrl = None
        self.paper = None
        self.book = None

    # ---------- setup ----------
    def start(self) -> bool:
        live_ok = self.broker.connect(sorted(set(B.symbols) | set(B.shadow_symbols)))
        if not live_ok:
            if self.broker.mt5 is not None and B.require_demo:
                # MT5 আছে কিন্তু connect/demo যাচাই ব্যর্থ => কখনো চালাব না
                return False
            if not CONFIG.exec.dry_run:
                log.error("MT5 সংযোগ নেই — DRY_RUN ছাড়া চালানো যাবে না।")
                return False
            log.warning("MT5 নেই — data feed (cache/yfinance) দিয়ে শুধু paper signal।")
        eq0 = self.broker.equity()
        if CONFIG.exec.dry_run:
            self.paper = PaperBook(self.state, eq0)
            self.book = self.paper
        else:
            self.book = LiveBook(self.broker)
        st = self.state
        st.setdefault("peak_equity", eq0)
        st.setdefault("halted", False)
        st.setdefault("known_tickets", [])
        try:
            from utils.telegram_control import ControlState, start_listener
            self.ctrl = ControlState()
            start_listener(self.ctrl)
        except Exception as e:
            log.warning(f"Telegram listener চালু হয়নি: {e}")
        mode = "🧪 DRY_RUN (paper)" if CONFIG.exec.dry_run else "🟢 DEMO (আসল demo order)"
        msg = (f"🤖 <b>Bot v2 চালু</b> | {mode}\nSymbols: {', '.join(B.symbols)} | "
               f"TF {B.timeframe}\nStrategy: {self.params.label()} | risk {B.risk_frac:.2%}/trade\n"
               f"👻 Shadow learning: {len(B.shadow_symbols) if self.shadow else 0} symbol × "
               f"{len(PARAM_GRID)} variant (virtual)")
        log.info(msg.replace("<b>", "").replace("</b>", ""))
        if CONFIG.notify.notify_risk:
            tg_send(msg)
        self.sizing_check(eq0)
        return True

    def sizing_check(self, eq: float) -> list:
        """
        চালুর সময় যাচাই: বর্তমান equity ও risk সীমায় min lot (0.01) নেওয়া যায় কি?
        H1-এ stop চওড়া (gold ≈ $60/0.01 lot) — ছোট account-এ সব trade skip হতে পারে।
        চুপচাপ skip না করে আগেই পরিষ্কার জানাই।
        """
        warn = []
        for sym in self.trade_symbols():
            try:
                df = self.bars(sym)
                if df is None or len(df) < 50:
                    continue
                P = self.params_for(sym)
                dec = latest_decision(df, P)
                if dec["atr"] <= 0:
                    continue
                sz = size_position(eq, B.risk_frac, P.stop_atr * dec["atr"], dec["close"],
                                   self.spec(sym), B.max_risk_usd,
                                   mt5=self.broker.mt5 if self.broker.connected else None)
                if not sz.ok and sz.risk_usd > 0:
                    need = sz.risk_usd / max(B.risk_frac, 1e-9)
                    warn.append(f"{sym}: min lot-এর ঝুঁকি ≈ ${sz.risk_usd:.0f}, কিন্তু সীমা "
                                f"${min(eq * B.risk_frac, B.max_risk_usd):.0f} — trade skip হবে। "
                                f"উপায়: demo balance ≥ ${need:,.0f} (BOT_MAX_RISK_USD ≥ "
                                f"{sz.risk_usd:.0f}), অথবা Standard Cent account।")
            except Exception as e:
                log.debug(f"sizing_check {sym}: {e}")
        for w in warn:
            log.warning("⚠️ " + w)
        if warn and CONFIG.notify.notify_risk:
            tg_send("⚠️ <b>Sizing সতর্কতা</b>\n" + "\n".join(warn))
        return warn

    # ---------- data ----------
    def bars(self, symbol):
        if symbol in self._bars_cache:
            return self._bars_cache[symbol]
        if self.broker.connected:
            # সস্তা যাচাই: শেষ বন্ধ bar বদলায়নি => আগের data-ই (MT5-এ চাপ কম)
            tip = self.broker.closed_bars(symbol, B.timeframe, 1)
            old = self._df_store.get(symbol)
            if tip is not None and old is not None and len(old) and \
                    old["time"].iloc[-1] == tip["time"].iloc[-1]:
                df = old
            else:
                df = self.broker.closed_bars(symbol, B.timeframe, B.history_bars)
                if df is not None:
                    self._df_store[symbol] = df
            self._bars_cache[symbol] = df
            return df
        from data.feed import get_bars_for_symbol
        df = get_bars_for_symbol(symbol)
        # শেষ bar forming হতে পারে => বাদ দিই
        df = resample_closed(df.iloc[:-1], B.timeframe)
        return df.tail(B.history_bars).reset_index(drop=True)

    def params_for(self, symbol) -> StrategyParams:
        return self.per_symbol.get(symbol, self.params)

    def trade_symbols(self) -> list:
        """BOT_SYMBOLS + learning-এ promote হওয়া symbol (auto_promote চালু থাকলে)।"""
        out = list(B.symbols)
        if B.auto_promote:
            out += [s for s in self.per_symbol if s not in out]
        return out

    def run_learning(self):
        """দিনে একবার: shadow ফল যাচাই, পাস করলে promote, খারাপ হলে demote।"""
        if self.shadow is None:
            return
        try:
            from learning.learn import run_learning, summary_text
            tab, t_crit, changes, pooled = run_learning(
                apply=B.auto_promote, min_trades=B.learn_min_trades,
                min_days=B.learn_min_days, n_symbols=len(B.shadow_symbols))
            txt = summary_text(tab, t_crit, changes, pooled=pooled)
            self.learning_snapshot = {
                "updated": datetime.now().strftime("%Y-%m-%d %H:%M"),
                "trades": int(tab["n"].sum()) if not tab.empty else 0,
                "pooled": pooled.head(12).round(3).to_dict("records") if not pooled.empty else [],
                "pairs": tab.head(10).round(3).to_dict("records") if not tab.empty else [],
                "changes": changes}
            log.info(txt.replace("<b>", "").replace("</b>", ""))
            if changes:
                self.params, self.per_symbol = load_strategy_config()
            if CONFIG.notify.notify_risk:
                tg_send(txt)
        except Exception as e:
            log.warning(f"learning ব্যর্থ: {e}")

    def spec(self, symbol):
        return live_spec(symbol, self.broker.mt5) if self.broker.connected else offline_spec(symbol)

    def equity(self) -> float:
        if self.paper is not None:
            marks = {s: a.get("close") for s, a in self.analyses.items() if a.get("close")}
            return self.paper.equity(marks)
        return self.broker.equity()

    # ---------- day / risk bookkeeping ----------
    def roll_day(self, now, eq):
        st = self.state
        today = now.date().isoformat()
        if st.get("day") != today:
            st.update(day=today, day_start_equity=eq, consec_losses=0, trades_today={})
            log.info(f"📅 নতুন দিন {today} | শুরু equity ${eq:,.2f}")
            self.run_learning()

    def track_closes(self, eq):
        st = self.state
        current = {p["ticket"] for p in self.book.positions()}
        for t in [t for t in st["known_tickets"] if t not in current]:
            pnl = self.book.closed_pnl(t)
            pnl = 0.0 if pnl is None else pnl
            st["consec_losses"] = st.get("consec_losses", 0) + 1 if pnl < 0 else 0
            log.info(f"{'✅' if pnl >= 0 else '🔻'} ticket {t} ক্লোজ | P&L ${pnl:.2f}")
            try:
                from utils.journal import log_event
                log_event("CLOSE", "", 0, 0, 0, 0, 0, eq, note=f"v2 ticket={t} pnl={pnl:.2f}")
            except Exception:
                pass
            if CONFIG.notify.notify_trades:
                tg_send(f"{'✅' if pnl >= 0 else '🔻'} Trade closed #{t} P&L <b>${pnl:.2f}</b> | "
                        f"Equity ${eq:,.2f}")
        st["known_tickets"] = sorted(current)

    def risk_gate(self, eq) -> tuple[bool, str]:
        st = self.state
        st["peak_equity"] = max(st.get("peak_equity", eq), eq)
        dd = (st["peak_equity"] - eq) / st["peak_equity"] if st["peak_equity"] > 0 else 0
        if st.get("halted"):
            return False, "🛑 HALTED (max DD) — bot_state.json-এ halted=false করে হাতে চালু করুন"
        if dd >= B.max_dd_stop:
            st["halted"] = True
            n = self.close_everything("max_dd")
            msg = f"🛑 <b>Max drawdown {dd:.1%}</b> — {n} position বন্ধ, bot halt।"
            log.error(msg); tg_send(msg)
            return False, "max DD"
        ds = st.get("day_start_equity", eq)
        if ds > 0 and (ds - eq) / ds >= B.daily_loss_limit:
            return False, f"📉 দৈনিক লস {(ds - eq) / ds:.1%} ≥ {B.daily_loss_limit:.0%}"
        if B.two_loss_rule and st.get("consec_losses", 0) >= 2:
            return False, "✌️ পরপর ২ লস — আজ আর নতুন trade নয়"
        return True, ""

    def close_everything(self, why) -> int:
        n = 0
        for p in self.book.positions():
            p["_mark"] = self.analyses.get(p["symbol"], {}).get("close", p["entry"])
            n += bool(self.book.close(p, why))
        return n

    # ---------- per symbol ----------
    def process_symbol(self, symbol, now, eq, gate_ok, gate_reason, active):
        df = self.bars(symbol)
        if df is None or len(df) < 200:
            self.analyses[symbol] = {"symbol": symbol, "error": "data নেই/কম"}
            return
        bar_t = str(df["time"].iloc[-1])
        if self.last_bar.get(symbol) == bar_t:
            return                                   # নতুন বন্ধ bar নেই
        self.last_bar[symbol] = bar_t
        spec = self.spec(symbol)
        P = self.params_for(symbol)
        dec = latest_decision(df, P, spec.session_hours_utc)
        last = df.iloc[-1]
        if self.paper is not None:
            self.paper.check_stops(symbol, last)

        info = {"symbol": symbol, "price": round(dec["close"], 5), "close": dec["close"],
                "direction": dec["action"], "signal": dec["action"], "probability": 0,
                "horizon_hours": P.lookback_h,
                "target_usd": round(P.stop_atr * dec["atr"], 4),
                "target_price": "-", "rsi": "-", "trend": P.kind,
                "bar": bar_t, "blocked": "", "trading": False}

        # ---- খোলা position: exit / trailing ----
        mine = self.book.positions(symbol)
        for p in mine:
            p["_mark"] = dec["close"]
            exit_now = (p["dir"] > 0 and (dec["long_exit"] or dec["action"] == "SELL")) or \
                       (p["dir"] < 0 and (dec["short_exit"] or dec["action"] == "BUY"))
            if exit_now:
                self.book.close(p, "signal_exit")
                continue
            if dec["atr"] > 0:
                trail = dec["close"] - p["dir"] * P.stop_atr * dec["atr"]
                better = (p["dir"] > 0 and trail > (p["sl"] or 0)) or \
                         (p["dir"] < 0 and (not p["sl"] or trail < p["sl"]))
                if better:
                    self.book.modify_sl(p, trail)
            info["trading"] = True

        # ---- নতুন entry ----
        if dec["action"] == "HOLD" or self.book.positions(symbol):
            self.analyses[symbol] = info
            return
        d = 1 if dec["action"] == "BUY" else -1
        reason = ""
        trades_today = self.state.setdefault("trades_today", {})
        if not active:
            reason = "⏸️ dashboard-এ বন্ধ"
        elif not gate_ok:
            reason = gate_reason
        elif self.ctrl is not None and self.ctrl.paused:
            reason = "⏸️ Telegram /pause"
        elif len(self.book.positions()) >= B.max_open_total:
            reason = f"মোট open সীমা {B.max_open_total}"
        elif trades_today.get(symbol, 0) >= B.max_trades_per_day:
            reason = f"আজকের trade সীমা {B.max_trades_per_day}"
        else:
            if self.broker.connected:
                spread = self.broker.spread_price(symbol)
                base_spread = offline_spec(symbol).spread
                if spread is None:
                    reason = "📏 tick/spread পাওয়া যায়নি (fail-closed)"
                elif spread > B.max_spread_mult * base_spread:
                    reason = f"📏 spread {spread:.5g} > {B.max_spread_mult}× গড়"
            if not reason:
                ok, why = self.news.ok(now)
                if not ok:
                    reason = why
        if reason:
            info["blocked"] = reason
            log.info(f"{symbol}: {dec['action']} signal কিন্তু বাদ — {reason}")
            self.analyses[symbol] = info
            return

        sl_dist = P.stop_atr * dec["atr"]
        sz = size_position(eq, B.risk_frac, sl_dist, dec["close"], spec, B.max_risk_usd,
                           mt5=self.broker.mt5 if self.broker.connected else None,
                           direction=dec["action"])
        if not sz.ok:
            info["blocked"] = sz.reason
            log.info(f"{symbol}: sizing skip — {sz.reason}")
            self.analyses[symbol] = info
            return
        if self.book.open(symbol, d, sz.lot, sl_dist, dec["close"]):
            trades_today[symbol] = trades_today.get(symbol, 0) + 1
            info["trading"] = True
            try:
                from utils.journal import log_event
                log_event("OPEN", dec["action"], sz.lot, dec["close"], sl_dist, 0, 0, eq,
                          note=f"v2 {symbol} {P.label()} risk=${sz.risk_usd:.2f}")
            except Exception:
                pass
            if CONFIG.notify.notify_trades:
                tg_send(f"📈 <b>{dec['action']} {symbol}</b> {sz.lot} lot\n"
                        f"SL দূরত্ব {sl_dist:.5g} | ঝুঁকি ${sz.risk_usd:.2f} "
                        f"({sz.risk_usd / eq:.2%})")
        self.analyses[symbol] = info

    # ---------- dashboard / telegram sync ----------
    def control_flags(self):
        try:
            import runtime_state as rs
            c = rs.load_control()
        except Exception:
            return set(B.symbols), False
        if c.get("close_all"):
            n = self.close_everything("dashboard_close_all")
            log.warning(f"Dashboard Close-All: {n}")
            rs.update_control(close_all=False)
        sel = set(c.get("selected_pairs") or [])
        active = {s for s in B.symbols if s in sel} if sel else set(B.symbols)
        return active, bool(c.get("paused")) or bool(c.get("stop"))

    def write_status(self, eq, paused):
        try:
            import runtime_state as rs
            rs.save_status({
                "updated": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "mode": "DRY_RUN" if CONFIG.exec.dry_run else "DEMO",
                "equity": round(eq, 2), "open_trades": len(self.book.positions()),
                "paused": paused, "selected_pairs": self.trade_symbols(),
                "halted": self.state.get("halted", False),
                "analyses": [{k: v for k, v in a.items() if k != "close"}
                             for a in self.analyses.values()],
                "strategy": self.params.label(),
                "account_type": account_type(),
                "learning": self.learning_snapshot,
            })
        except Exception:
            pass
        if self.ctrl is not None:
            self.ctrl.equity = eq
            self.ctrl.open_trades = len(self.book.positions())

    # ---------- main loop ----------
    def step(self):
        now = datetime.now(timezone.utc)
        eq = self.equity()
        self.roll_day(now, eq)
        self.track_closes(eq)
        if self.ctrl is not None and self.ctrl.close_all_requested:
            self.ctrl.close_all_requested = False
            n = self.close_everything("telegram_close_all")
            tg_send(f"🔻 Close-all: {n} position বন্ধ।")
        active, dash_paused = self.control_flags()
        gate_ok, gate_reason = self.risk_gate(eq)
        if dash_paused:
            gate_ok, gate_reason = False, "⏸️ dashboard pause"
        self._bars_cache = {}
        for s in self.trade_symbols():
            try:
                self.process_symbol(s, now, eq, gate_ok, gate_reason,
                                    s in active or s in self.per_symbol)
            except Exception as e:
                log.exception(f"{s}: ত্রুটি {e}")
                self.analyses[s] = {"symbol": s, "error": str(e)[:120]}
        if self.shadow is not None:                # 👻 virtual learning (order যায় না)
            n_closed = 0
            for s in B.shadow_symbols:
                try:
                    n_closed += self.shadow.update(s, self.bars(s))
                except Exception as e:
                    log.warning(f"shadow {s}: {e}")
            self.shadow.save()
            if n_closed:
                log.info(f"👻 shadow: {n_closed}টা virtual trade বন্ধ হলো (learning data)")
        self.track_closes(self.equity())
        self.write_status(self.equity(), dash_paused)
        save_state(self.state_path, self.state)

    def run(self, once=False):
        lock = HeartbeatLock(os.path.join(HERE, B.lock_file))
        if not lock.acquire():
            log.error("আরেকটা bot ইতিমধ্যে চলছে (bot.lock)। একটাই চালান।")
            return 3
        try:
            if not self.start():
                return 3
            while True:
                lock.beat()
                self.step()
                if once or (self.ctrl is not None and self.ctrl.stop):
                    break
                time.sleep(B.poll_seconds)
        except KeyboardInterrupt:
            log.info("⏹️ থামানো হলো (Ctrl+C)।")
        finally:
            save_state(self.state_path, self.state)
            self.broker.shutdown()
            lock.release()
        return 0


def main():
    ap = argparse.ArgumentParser(description="Bot v2 (demo-only, simple trend strategy)")
    ap.add_argument("--once", action="store_true", help="একবার চালিয়ে বের হও (test)")
    a = ap.parse_args()
    print("=" * 62)
    print("  🤖 BOT v2 —", "DRY_RUN (paper)" if CONFIG.exec.dry_run else "DEMO orders")
    print("  ⚠️ কোনো লাভের নিশ্চয়তা নেই। শুধু demo account-এ চালান।")
    print("=" * 62)
    sys.exit(Bot().run(once=a.once))


if __name__ == "__main__":
    main()
