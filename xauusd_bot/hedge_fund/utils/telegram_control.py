"""
📋 Telegram Command Control
===========================
ফোন থেকে bot নিয়ন্ত্রণ — কম্পিউটারের কাছে না গিয়েও। সমর্থিত command:

  /status    -> এখনকার অবস্থা (equity, open trades, mode)
  /balance   -> account balance/equity
  /positions -> খোলা trade-এর তালিকা
  /pause     -> নতুন trade বন্ধ (existing চলবে)
  /resume    -> আবার trade চালু
  /closeall  -> সব খোলা trade ক্লোজ (live mode-এ)
  /stop      -> পুরো bot বন্ধ
  /help      -> command তালিকা

কীভাবে কাজ করে: getUpdates (long-poll) দিয়ে নতুন message পড়ে; একটা ভাগ করা
ControlState object দিয়ে main loop-কে জানায় (pause/stop ইত্যাদি)।
শুধু আপনার নিজের chat_id থেকে command মানে (নিরাপত্তা)।
"""
import json
import threading
import time
import urllib.request
import urllib.parse

from settings import CONFIG
from utils.logger import get_logger
from utils.notifier import auto_detect_chat_id, send as tg_send

log = get_logger("tg-ctrl")


class ControlState:
    """main loop ও listener-এর মধ্যে ভাগ করা অবস্থা।"""
    def __init__(self):
        self.paused = False
        self.stop = False
        self.close_all_requested = False
        # broker/equity তথ্য main loop সেট করে দেয় (listener পড়ে দেখায়)
        self.equity = 0.0
        self.open_trades = 0
        self.last_signal = "-"
        self.last_price = 0.0


def _api(method, params=None):
    n = CONFIG.notify
    url = f"https://api.telegram.org/bot{n.token}/{method}"
    data = urllib.parse.urlencode(params or {}).encode()
    try:
        with urllib.request.urlopen(url, data=data, timeout=35) as r:
            return json.load(r)
    except Exception:
        return {}


def _handle(text, state: ControlState):
    text = text.strip().lower()
    if text in ("/status", "status"):
        mode = "🧪 DRY_RUN" if CONFIG.exec.dry_run else "🔴 LIVE"
        pause = "⏸️ PAUSED" if state.paused else "▶️ running"
        return (f"📊 <b>Status</b>\nMode: {mode} | {pause}\n"
                f"Equity: ${state.equity:.2f}\n"
                f"Open trades: {state.open_trades}\n"
                f"Last: {state.last_signal} @ {state.last_price:.2f}\n"
                f"Symbol: {CONFIG.data.symbol}")
    if text in ("/balance", "balance"):
        return f"💰 Equity: ${state.equity:.2f}"
    if text in ("/positions", "positions"):
        return f"📂 Open trades: {state.open_trades}"
    if text in ("/pause", "pause"):
        state.paused = True
        return "⏸️ <b>Paused</b> — নতুন trade বন্ধ (existing চলবে)।"
    if text in ("/resume", "resume"):
        state.paused = False
        return "▶️ <b>Resumed</b> — trade আবার চালু।"
    if text in ("/closeall", "closeall"):
        state.close_all_requested = True
        return "🔻 <b>Close-all</b> অনুরোধ পাঠানো হলো।"
    if text in ("/stop", "stop"):
        state.stop = True
        return "🛑 <b>Stopping bot</b>..."
    if text in ("/help", "help", "/start"):
        return ("📋 <b>Commands</b>\n"
                "/status — অবস্থা\n/balance — ব্যালেন্স\n"
                "/positions — খোলা trade\n/pause — trade বন্ধ\n"
                "/resume — চালু\n/closeall — সব ক্লোজ\n/stop — bot বন্ধ")
    return None


def start_listener(state: ControlState) -> threading.Thread | None:
    """background thread-এ Telegram command শোনা শুরু করে।"""
    n = CONFIG.notify
    if not n.enabled or not n.token:
        return None
    my_chat = auto_detect_chat_id()   # শুধু .env-এর TELEGRAM_CHAT_ID
    if not my_chat:
        log.warning("🔒 TELEGRAM_CHAT_ID নেই — command listener চালু হবে না (নিরাপত্তা)।")
        return None

    def loop():
        offset = None
        log.info("📋 Telegram command listener চালু (/help পাঠান)।")
        # পুরোনো জমে থাকা update বাদ দিতে শুরুতে offset সেট
        init = _api("getUpdates", {"timeout": 0})
        if init.get("result"):
            offset = init["result"][-1]["update_id"] + 1
        while not state.stop:
            params = {"timeout": 25}
            if offset is not None:
                params["offset"] = offset
            resp = _api("getUpdates", params)
            for u in resp.get("result", []):
                offset = u["update_id"] + 1
                msg = u.get("message") or u.get("edited_message") or {}
                chat_id = str(msg.get("chat", {}).get("id", ""))
                text = msg.get("text", "")
                if not text:
                    continue
                # নিরাপত্তা: শুধু নিজের chat থেকে command
                # (আগে my_chat ফাঁকা হলে যে-কারো command মানত — এখন কঠোর মিল)
                if chat_id != str(my_chat):
                    log.warning(f"অচেনা chat ({chat_id}) থেকে command উপেক্ষা করা হলো।")
                    continue
                reply = _handle(text, state)
                if reply:
                    tg_send(reply)
                    log.info(f"command: {text}")
            time.sleep(1)

    t = threading.Thread(target=loop, daemon=True)
    t.start()
    return t
