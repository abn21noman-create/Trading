"""
ডাটা ফিড — সবগুলোই READ-ONLY। কোনোটাই Quotex অ্যাকাউন্টে লগইন করে না বা অর্ডার পাঠায় না।

  ReplayFeed      — CSV/DataFrame রিপ্লে (অফলাইন টেস্ট, কোনো key লাগে না)
  CBTradersFeed   — api1.api.cbtradersbd.com (পেইড key: X-BOT-AUTH-KEY)
  OTChartsFeed    — otcharts.com (ফ্রি key: Authorization: Bearer)

⚠️ থার্ড-পার্টি ফিডের দাম Quotex-এর স্ক্রিনের দামের সাথে হুবহু না-ও মিলতে পারে।
   paper মোডে আগে কয়েক দিন মিলিয়ে দেখো (signal_bot.py journal-এ দাম লেখা থাকে)।
"""
import json
import time
import urllib.parse
import urllib.request
from typing import Optional

import pandas as pd

from .payoff import normalize_payout

_T_KEYS = ("time", "t", "timestamp", "from", "date", "datetime", "open_time")
_O_KEYS = ("open", "o")
_H_KEYS = ("high", "h", "max")
_L_KEYS = ("low", "l", "min")
_C_KEYS = ("close", "c")


def _pick(d: dict, keys):
    for k in keys:
        if k in d:
            return d[k]
    raise KeyError(keys)


def _to_ts(v) -> pd.Timestamp:
    if isinstance(v, (int, float)) or (isinstance(v, str) and v.replace(".", "", 1).isdigit()):
        v = float(v)
        return pd.Timestamp(v / 1000 if v > 1e11 else v, unit="s")
    ts = pd.Timestamp(v)
    return ts.tz_convert(None) if ts.tzinfo else ts


def parse_candles(payload) -> pd.DataFrame:
    """বিভিন্ন JSON আকার সহ্য করে: [[t,o,h,l,c],...] / [{time,open,...}] / {"candles": [...]} ইত্যাদি।
    ফেরত: time(UTC-naive, ক্যান্ডেলের শুরু), open, high, low, close — পুরোনো → নতুন।"""
    rows = payload
    if isinstance(payload, dict):
        for k in ("candles", "data", "result", "items", "bars"):
            if k in payload:
                rows = payload[k]
                break
        if isinstance(rows, dict):  # {"data": {"candles": [...]}}
            return parse_candles(rows)
    if not isinstance(rows, list):
        raise ValueError("candle payload format চিনতে পারিনি")
    out = []
    for r in rows:
        if isinstance(r, (list, tuple)):
            t, o, h, l, c = r[:5]
        else:
            t = _pick(r, _T_KEYS); o = _pick(r, _O_KEYS); h = _pick(r, _H_KEYS)
            l = _pick(r, _L_KEYS); c = _pick(r, _C_KEYS)
        out.append((_to_ts(t), float(o), float(h), float(l), float(c)))
    df = pd.DataFrame(out, columns=["time", "open", "high", "low", "close"])
    return df.drop_duplicates("time").sort_values("time").reset_index(drop=True)


def find_payout(payload, symbol: str) -> Optional[float]:
    """/pairs-জাতীয় JSON থেকে symbol-এর payout খোঁজে (না পেলে None)।"""
    sym = symbol.lower()
    stack = [payload]
    while stack:
        x = stack.pop()
        if isinstance(x, dict):
            names = [str(x.get(k, "")).lower() for k in ("symbol", "asset", "name", "id", "pair")]
            if sym in names:
                for k in ("payout", "profit", "payout_percent", "percent", "return"):
                    if k in x and x[k] is not None:
                        try:
                            return normalize_payout(x[k])
                        except (TypeError, ValueError):
                            pass
            if symbol in x and isinstance(x[symbol], (int, float, str)):
                try:
                    return normalize_payout(x[symbol])
                except ValueError:
                    pass
            stack.extend(x.values())
        elif isinstance(x, list):
            stack.extend(x)
    return None


def drop_open_candle(df: pd.DataFrame, now: pd.Timestamp, tf_sec: int = 60) -> pd.DataFrame:
    """এখনো চলমান (বন্ধ হয়নি) ক্যান্ডেল বাদ — শুধু বন্ধ ক্যান্ডেলে সিগন্যাল, নইলে repaint।"""
    return df[df["time"] + pd.Timedelta(seconds=tf_sec) <= now].reset_index(drop=True)


class _HttpFeed:
    base = ""
    timeout = 15

    def _headers(self):
        return {}

    def _get(self, path: str, params: dict):
        url = self.base.rstrip("/") + path + "?" + urllib.parse.urlencode(params)
        req = urllib.request.Request(url, headers={"User-Agent": "quotex-paper-bot/1.0", **self._headers()})
        with urllib.request.urlopen(req, timeout=self.timeout) as r:
            return json.loads(r.read().decode("utf-8"))

    def now(self) -> pd.Timestamp:
        return pd.Timestamp(time.time(), unit="s")


class CBTradersFeed(_HttpFeed):
    """https://api1.api.cbtradersbd.com — /candles আর /pairs (openapi v2.6.0 অনুযায়ী)।"""

    def __init__(self, api_key: str, base: str = "https://api1.api.cbtradersbd.com", broker: str = "quotex"):
        if not api_key:
            raise ValueError("CBTRADERS_API_KEY খালি — এই ফিড পেইড key ছাড়া চলে না")
        self.key, self.base, self.broker = api_key, base, broker

    def _headers(self):
        return {"X-BOT-AUTH-KEY": self.key}

    def closed_candles(self, symbol: str, count: int = 120) -> pd.DataFrame:
        js = self._get("/candles", {"symbol": symbol, "timeframe": 60, "count": min(count, 500),
                                    "broker": self.broker})
        return drop_open_candle(parse_candles(js), self.now())

    def payout(self, symbol: str) -> Optional[float]:
        try:
            return find_payout(self._get("/pairs", {"broker": self.broker}), symbol)
        except Exception:
            return None


class OTChartsFeed(_HttpFeed):
    """https://otcharts.com/v1/candles — ফ্রি key-তে candle; payout শুধু পেইড প্ল্যানে।"""

    def __init__(self, api_key: str, base: str = "https://otcharts.com/v1", venue: str = "quotex"):
        if not api_key:
            raise ValueError("OTCHARTS_API_KEY খালি")
        self.key, self.base, self.venue = api_key, base, venue

    def _headers(self):
        return {"Authorization": f"Bearer {self.key}"}

    def closed_candles(self, symbol: str, count: int = 120) -> pd.DataFrame:
        js = self._get("/candles", {"venue": self.venue, "symbol": symbol, "tf": 60, "limit": count})
        return drop_open_candle(parse_candles(js), self.now())

    def payout(self, symbol: str) -> Optional[float]:
        return None


class ReplayFeed:
    """অফলাইন রিপ্লে: {symbol: DataFrame(time, open, high, low, close)}।
    `step()` প্রতি কলে "ঘড়ি" এক মিনিট এগোয়; closed_candles() শুধু ঘড়ির আগের বন্ধ ক্যান্ডেল দেয়।"""

    def __init__(self, data: dict, payouts: Optional[dict] = None, start_index: int = 60):
        self.data = {k: v.reset_index(drop=True) for k, v in data.items()}
        self.payouts = payouts or {}
        first = next(iter(self.data.values()))
        self._times = first["time"]
        self._i = start_index
        self.clock = self._times.iloc[self._i] + pd.Timedelta(minutes=1)

    def step(self) -> bool:
        self._i += 1
        if self._i >= len(self._times):
            return False
        self.clock = self._times.iloc[self._i] + pd.Timedelta(minutes=1)
        return True

    def now(self) -> pd.Timestamp:
        return self.clock

    def closed_candles(self, symbol: str, count: int = 120) -> pd.DataFrame:
        df = self.data[symbol]
        if not hasattr(self, "_tcache"):
            self._tcache = {}
        t = self._tcache.setdefault(symbol, df["time"].values)
        j = int(t.searchsorted(self.clock.to_datetime64(), side="left"))
        out = df.iloc[max(0, j - count):j]
        return drop_open_candle(out, self.clock).reset_index(drop=True)

    def payout(self, symbol: str) -> Optional[float]:
        return self.payouts.get(symbol)
