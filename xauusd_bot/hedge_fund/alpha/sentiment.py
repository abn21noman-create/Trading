"""
News Sentiment Filter (FinBERT)
===============================
খারাপ খবরের সময় trade বন্ধ রাখে — একটা "risk shield"। গবেষণায় দেখা গেছে
গড় sentiment খুব নেতিবাচক হলে (যেমন < -0.7) trade না করলে drawdown কমে
(arxiv 2601.19504, FinBERT integration)।

ডিজাইন — যেকোনো মেশিনে চলে:
  - transformers + FinBERT থাকলে => আসল financial sentiment
  - না থাকলে => keyword-ভিত্তিক lightweight sentiment (offline, নির্ভরযোগ্য)

খবর কোথা থেকে আসবে:
  - আপনি headline list দিতে পারেন (manual / RSS / API)
  - কিছু না দিলে neutral ধরে নেয় (trade আটকায় না)
"""
import re
from settings import CONFIG
from utils.logger import get_logger

log = get_logger("sentiment")

# Gold-সম্পর্কিত নেতিবাচক/ইতিবাচক keyword (FinBERT না থাকলে fallback)
_NEG = ["crash", "plunge", "selloff", "sell-off", "tumble", "slump", "fear",
        "recession", "hawkish", "rate hike", "war", "crisis", "default",
        "inflation surge", "panic", "collapse", "sanction", "conflict",
        "downgrade", "bearish", "drop", "fall", "weak", "loss", "risk-off"]
_POS = ["rally", "surge", "soar", "gain", "bullish", "safe haven", "dovish",
        "rate cut", "stimulus", "demand", "rise", "jump", "strong", "boost",
        "record high", "risk-on", "optimism", "recovery"]


class _FinBERT:
    """transformers FinBERT wrapper (lazy load)।"""
    def __init__(self):
        self.pipe = None
        self.ok = False
        try:
            from transformers import pipeline
            self.pipe = pipeline("sentiment-analysis",
                                 model="ProsusAI/finbert")
            self.ok = True
            log.info("FinBERT লোড হয়েছে (আসল financial sentiment)।")
        except Exception:
            log.info("FinBERT নেই — keyword fallback ব্যবহার হবে।")

    def score(self, text: str) -> float:
        """একটা headline-এর sentiment: -1 (খুব খারাপ) .. +1 (খুব ভালো)।"""
        res = self.pipe(text[:512])[0]
        label = res["label"].lower()
        s = res["score"]
        if label == "positive":
            return s
        if label == "negative":
            return -s
        return 0.0


def _keyword_score(text: str) -> float:
    t = " " + re.sub(r"[^a-z ]", " ", text.lower()) + " "
    neg = sum(t.count(" " + w + " ") + t.count(w) for w in _NEG)
    pos = sum(t.count(" " + w + " ") + t.count(w) for w in _POS)
    total = neg + pos
    if total == 0:
        return 0.0
    return (pos - neg) / total


class SentimentFilter:
    def __init__(self):
        self._finbert = None  # lazy

    def _backend(self):
        if self._finbert is None and CONFIG.sentiment.use_finbert:
            self._finbert = _FinBERT()
        return self._finbert

    def average_sentiment(self, headlines: list[str]) -> float:
        """একগুচ্ছ headline-এর গড় sentiment (-1..+1)।"""
        if not headlines:
            return 0.0
        fb = self._backend()
        scores = []
        for h in headlines:
            if fb and fb.ok:
                try:
                    scores.append(fb.score(h))
                    continue
                except Exception:
                    pass
            scores.append(_keyword_score(h))
        return sum(scores) / len(scores)

    def allow_trade(self, headlines: list[str], direction: str) -> tuple[bool, float, str]:
        """
        খবরের ভিত্তিতে trade অনুমোদন।
        - গড় sentiment খুব নেতিবাচক => কোনো trade নয় (shield)
        - BUY হলেও খবর bearish, বা SELL হলেও খবর bullish => সতর্কতায় বাদ
        ফেরত: (allow, avg_score, reason)
        """
        cfg = CONFIG.sentiment
        if not cfg.enabled or not headlines:
            return True, 0.0, "sentiment off/no-news"

        avg = self.average_sentiment(headlines)

        if avg <= cfg.block_below:
            return False, avg, f"🛡️ খবর খুব নেতিবাচক ({avg:+.2f}) — trade বন্ধ"
        if avg >= cfg.block_above_for_short and direction == "SELL":
            return False, avg, f"খবর ইতিবাচক ({avg:+.2f}) — SELL বাদ"
        if avg <= -cfg.block_above_for_short and direction == "BUY":
            return False, avg, f"খবর নেতিবাচক ({avg:+.2f}) — BUY বাদ"
        return True, avg, f"sentiment ok ({avg:+.2f})"
