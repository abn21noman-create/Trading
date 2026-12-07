"""
📰 Real-time News Headlines (RSS)
=================================
ফ্রি RSS feed থেকে gold/forex/market headline টেনে আনে — sentiment filter
(FinBERT/keyword) এগুলো বিশ্লেষণ করে খারাপ খবরে trade বন্ধ রাখে।

কোনো extra library লাগে না (urllib + হালকা XML parsing)। internet না থাকলে
খালি list ফেরত দেয় (filter trade আটকায় না)।
"""
import re
import time
import urllib.request
from utils.logger import get_logger

log = get_logger("news-feed")

# gold/USD-সম্পর্কিত ফ্রি RSS উৎস
_FEEDS = [
    "https://www.investing.com/rss/news_1.rss",        # general market
    "https://www.investing.com/rss/commodities_Gold.rss",
    "https://feeds.marketwatch.com/marketwatch/marketpulse/",
]

_cache = {"items": [], "ts": 0}
_CACHE_SEC = 300        # ৫ মিনিট cache (বারবার fetch এড়াতে)


def _parse_titles(xml: str, limit: int = 15):
    titles = re.findall(r"<title>(.*?)</title>", xml, re.DOTALL | re.IGNORECASE)
    out = []
    for t in titles:
        t = re.sub(r"<!\[CDATA\[(.*?)\]\]>", r"\1", t, flags=re.DOTALL).strip()
        t = re.sub(r"<.*?>", "", t).strip()
        if t and len(t) > 8:
            out.append(t)
    return out[:limit]


def fetch_headlines(limit: int = 15) -> list[str]:
    """সাম্প্রতিক headline তালিকা (cache সহ)।"""
    if _cache["items"] and (time.time() - _cache["ts"] < _CACHE_SEC):
        return _cache["items"]
    heads = []
    for url in _FEEDS:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=8) as r:
                xml = r.read().decode("utf-8", "ignore")
            heads.extend(_parse_titles(xml))
        except Exception:
            continue
    # gold/USD/fed-সম্পর্কিত হলে অগ্রাধিকার (noise কমাতে)
    if heads:
        kw = ("gold", "dollar", "fed", "inflation", "rate", "cpi", "nfp",
              "powell", "treasury", "yield", "xau")
        relevant = [h for h in heads if any(k in h.lower() for k in kw)]
        heads = relevant if relevant else heads
        _cache["items"] = heads[:limit]
        _cache["ts"] = time.time()
        log.info(f"📰 {len(_cache['items'])} headline আনা হলো।")
    return _cache["items"]
