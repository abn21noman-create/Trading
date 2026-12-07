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

def auto_detect_chat_id() -> str:
    """
    🔒 নিরাপত্তা সংশোধন: আগে getUpdates থেকে "শেষ যে message দিয়েছে" তার chat_id
    নিয়ে নিত — ফলে token জানা যে-কেউ bot-এ message দিয়ে নিজেই "মালিক" হয়ে
    /closeall, /stop চালাতে পারত। এখন শুধু .env-এর TELEGRAM_CHAT_ID মানা হয়।
    (নামটা পুরোনো কোডের সাথে সামঞ্জস্যের জন্য রাখা।)
    """
    cid = str(CONFIG.notify.chat_id or "").strip()
    if not cid:
        log.warning("TELEGRAM_CHAT_ID সেট নেই — Telegram বন্ধ। .env-এ নিজের chat_id দিন "
                    "(@userinfobot থেকে জানতে পারবেন)।")
    return cid


def send(text: str) -> bool:
    n = CONFIG.notify
    if not n.enabled or not n.token:
        return False
    chat_id = str(n.chat_id or "").strip()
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
