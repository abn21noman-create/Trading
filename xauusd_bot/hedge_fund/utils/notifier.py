"""
Telegram Notifier
=================
প্রতি trade/signal/risk-alert ফোনে পাঠায়। বড় ফার্মে এটাকে "alerting" বলে।

সেটআপ (একবার):
  1. Telegram-এ @BotFather খুলে /newbot দিন -> একটা TOKEN পাবেন
  2. আপনার bot-কে একটা message পাঠান, তারপর খুলুন:
     https://api.telegram.org/bot<TOKEN>/getUpdates  -> "chat":{"id": ...} দেখুন
  3. settings.py-তে notify.token ও notify.chat_id বসান, enabled=True করুন

token না থাকলে চুপচাপ skip করে (কোনো error নয়)।
"""
import json
import os
import urllib.request
import urllib.parse

from settings import CONFIG
from utils.logger import get_logger

log = get_logger("notify")

# chat_id auto-detect করে এখানে cache করি (বারবার getUpdates এড়াতে)
_CHATID_CACHE = os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), ".telegram_chat_id")


def _cached_chat_id() -> str:
    if os.path.exists(_CHATID_CACHE):
        try:
            return open(_CHATID_CACHE, encoding="utf-8").read().strip()
        except Exception:
            pass
    return ""


def auto_detect_chat_id() -> str:
    """
    bot-এ পাঠানো message থেকে chat_id খুঁজে বের করে (getUpdates)।
    পেলে cache করে রাখে। আপনাকে শুধু একবার bot-এ যেকোনো message পাঠাতে হবে।
    """
    n = CONFIG.notify
    if not n.token:
        return ""
    # ১) settings-এ দেওয়া থাকলে সেটাই
    if n.chat_id:
        return str(n.chat_id)
    # ২) আগে cache করা থাকলে
    cached = _cached_chat_id()
    if cached:
        return cached
    # ৩) getUpdates থেকে খুঁজি
    try:
        url = f"https://api.telegram.org/bot{n.token}/getUpdates"
        with urllib.request.urlopen(url, timeout=8) as r:
            data = json.load(r)
        for u in reversed(data.get("result", [])):
            msg = u.get("message") or u.get("edited_message") or {}
            cid = msg.get("chat", {}).get("id")
            if cid:
                cid = str(cid)
                try:
                    with open(_CHATID_CACHE, "w", encoding="utf-8") as f:
                        f.write(cid)
                except Exception:
                    pass
                log.info(f"✅ Telegram chat_id auto-detect: {cid}")
                return cid
        log.warning("Telegram chat_id পাওয়া যায়নি — bot-এ একটা message পাঠান (যেমন 'hi')।")
    except Exception as e:
        log.warning(f"chat_id detect ব্যর্থ: {e}")
    return ""


def send(text: str) -> bool:
    n = CONFIG.notify
    if not n.enabled or not n.token:
        return False
    chat_id = str(n.chat_id) if n.chat_id else auto_detect_chat_id()
    if not chat_id:
        return False
    url = f"https://api.telegram.org/bot{n.token}/sendMessage"
    data = urllib.parse.urlencode({
        "chat_id": chat_id, "text": text, "parse_mode": "HTML"
    }).encode()
    try:
        with urllib.request.urlopen(url, data=data, timeout=8) as r:
            return json.loads(r.read()).get("ok", False)
    except Exception as e:
        log.warning(f"Telegram পাঠানো যায়নি: {e}")
        return False
