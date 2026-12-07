"""
Instrument Specs (প্রতিটা symbol-এর আলাদা contract size / spread / lot নিয়ম)
==========================================================================
আগের কোডের সবচেয়ে বড় bug: সব symbol-এ gold-এর contract_size=100 ও gold-এর
spread ধরা হতো। ফলে silver-এ ~২০% equity ঝুঁকিতে পড়ত, BTC/index-এ ভুল lot।

এখানে প্রতিটা symbol-এর জন্য আলাদা spec আছে:
  - offline default (backtest-এর জন্য; Exness Standard account-এর প্রকাশিত
    contract size ও আনুমানিক গড় spread থেকে)
  - live-এ MT5 `symbol_info()` থাকলে সেটাই ব্যবহার হয় (broker-এর আসল মান)

⚠️ spread-গুলো আনুমানিক গড়। news/রাত/সপ্তাহের শুরুতে spread অনেক বড় হয় —
তাই live-এ spread filter আসল tick spread দেখে সিদ্ধান্ত নেয়।
"""
from __future__ import annotations

import math
from dataclasses import dataclass, replace


@dataclass(frozen=True)
class InstrumentSpec:
    symbol: str
    contract_size: float          # 1.00 lot = কত unit (oz / coin / currency)
    spread: float                 # গড় spread (price এককে)
    slippage: float               # প্রতি দিকে আনুমানিক slippage (price এককে)
    commission_per_lot_side: float = 0.0   # Standard account-এ 0
    volume_min: float = 0.01
    volume_step: float = 0.01
    volume_max: float = 100.0
    tick_size: float = 0.01
    quote_ccy: str = "USD"        # profit কোন currency-তে (USDJPY => JPY)
    stops_level_points: int = 0   # broker-এর ন্যূনতম SL দূরত্ব (point)
    asset_class: str = "metal"    # metal / fx / crypto / index
    session_hours_utc: tuple = tuple(range(7, 21))   # entry-র অনুমোদিত ঘণ্টা


def _fx(sym, spread, quote="USD", tick=0.00001):
    return InstrumentSpec(sym, 100_000, spread, spread * 0.2, tick_size=tick,
                          quote_ccy=quote, asset_class="fx")


# ---- Offline defaults (Exness Standard, suffix "m") ----
#  সূত্র: Exness Help Center "Common trading terms" (contract size),
#  স্বাধীন review (XAUUSD Standard গড় spread ≈ 24 point = $0.24)।
_BASE: dict[str, InstrumentSpec] = {
    "XAUUSD": InstrumentSpec("XAUUSD", 100, 0.25, 0.05, tick_size=0.01,
                             asset_class="metal"),
    "XAGUSD": InstrumentSpec("XAGUSD", 5_000, 0.035, 0.007, tick_size=0.001,
                             asset_class="metal"),
    "EURUSD": _fx("EURUSD", 0.00010),   # Standard-এ পরীক্ষিত ≈ 0.8–1.1 pip
    "GBPUSD": _fx("GBPUSD", 0.00015),
    "AUDUSD": _fx("AUDUSD", 0.00012),
    "USDJPY": _fx("USDJPY", 0.015, quote="JPY", tick=0.001),
    "BTCUSD": InstrumentSpec("BTCUSD", 1, 20.0, 4.0, tick_size=0.01,
                             asset_class="crypto",
                             session_hours_utc=tuple(range(24))),
    "ETHUSD": InstrumentSpec("ETHUSD", 1, 1.6, 0.3, tick_size=0.01,
                             asset_class="crypto",
                             session_hours_utc=tuple(range(24))),
    "US30": InstrumentSpec("US30", 1, 3.0, 0.6, tick_size=0.01,
                           asset_class="index",
                           session_hours_utc=tuple(range(13, 20))),
    "USTEC": InstrumentSpec("USTEC", 1, 2.0, 0.4, tick_size=0.01,
                            asset_class="index",
                            session_hours_utc=tuple(range(13, 20))),
}

# Exness account suffix (m = Standard, c = Standard Cent, z = Zero ...)
_SUFFIXES = ("m", "c", "z", "r", ".", "_")


def base_symbol(symbol: str) -> str:
    """'XAUUSDm' -> 'XAUUSD', 'US30m' -> 'US30'."""
    s = symbol.upper()
    if s in _BASE:
        return s
    for b in sorted(_BASE, key=len, reverse=True):
        if s.startswith(b) and len(s) - len(b) <= 2:
            return b
    return s


# ---- Exness account type অনুযায়ী খরচ (গবেষণা: docs/RESEARCH_LOG_বাংলা.md) ----
# XAUUSD-এর প্রকাশিত গড় (30 Sep 2026): Standard 24, Pro 16.8, Raw 8 (+$3.5/side),
# Zero 4 (+$5.5/side) point। FX: Standard ≈ $8.9/lot, Raw ≈ $5.5/lot round-trip।
# অন্য instrument-এ একই অনুপাত ধরা হয় (আনুমানিক); crypto/index-এ Raw/Zero-র
# commission নিশ্চিত নয়, তাই সেখানে রক্ষণশীলভাবে Pro-র অনুপাত।
_ACCOUNT_PROFILES = {
    #            spread গুণক, commission per lot per side (metal/fx)
    "standard": (1.00, 0.0),
    "pro":      (0.70, 0.0),
    "raw":      (0.33, 3.5),
    "zero":     (0.17, 5.5),
}


def account_type() -> str:
    import os
    t = os.environ.get("BROKER_ACCOUNT_TYPE", "standard").strip().lower()
    return t if t in _ACCOUNT_PROFILES else "standard"


def offline_spec(symbol: str, account: str | None = None) -> InstrumentSpec:
    b = base_symbol(symbol)
    if b not in _BASE:
        raise KeyError(f"{symbol}: অজানা instrument — instruments.py-তে spec যোগ করুন।")
    spec = replace(_BASE[b], symbol=symbol)
    acc = account or account_type()
    mult, comm = _ACCOUNT_PROFILES[acc]
    if acc in ("raw", "zero") and spec.asset_class == "fx":
        # FX: প্রকাশিত মোট খরচ EURUSD Standard ≈ $8.9 vs Raw ≈ $5.5 => মোট ≈ 0.6 গুণ
        mult, comm = 0.6, 0.0
    elif acc in ("raw", "zero") and spec.asset_class != "metal":
        mult, comm = _ACCOUNT_PROFILES["pro"]
    if acc != "standard":
        spec = replace(spec, spread=spec.spread * mult, slippage=spec.slippage,
                       commission_per_lot_side=comm)
    return spec


def live_spec(symbol: str, mt5) -> InstrumentSpec:
    """MT5 symbol_info থেকে আসল spec (না পেলে offline default)।"""
    spec = offline_spec(symbol)
    try:
        info = mt5.symbol_info(symbol)
    except Exception:
        info = None
    if info is None:
        return spec
    point = getattr(info, "point", 0) or spec.tick_size
    spread_pts = getattr(info, "spread", 0) or 0
    return replace(
        spec,
        contract_size=float(getattr(info, "trade_contract_size", 0) or spec.contract_size),
        spread=float(spread_pts * point) if spread_pts else spec.spread,
        volume_min=float(getattr(info, "volume_min", 0) or spec.volume_min),
        volume_step=float(getattr(info, "volume_step", 0) or spec.volume_step),
        volume_max=float(getattr(info, "volume_max", 0) or spec.volume_max),
        tick_size=float(getattr(info, "trade_tick_size", 0) or point),
        quote_ccy=str(getattr(info, "currency_profit", "") or spec.quote_ccy),
        stops_level_points=int(getattr(info, "trade_stops_level", 0) or 0),
    )


def usd_per_price_unit_per_lot(spec: InstrumentSpec, price: float) -> float:
    """১.০০ lot-এ দাম ১ unit নড়লে কত USD লাভ/ক্ষতি।"""
    v = spec.contract_size
    if spec.quote_ccy.upper() == "USD":
        return v
    if spec.quote_ccy.upper() == "JPY" and price > 0:
        return v / price          # USDJPY: JPY profit -> USD
    return v                      # অজানা হলে USD ধরে নিই (live-এ order_calc_profit)


def round_lot_down(lot: float, spec: InstrumentSpec) -> float:
    """lot-কে volume_step-এ নিচের দিকে round (কখনো বেশি ঝুঁকি নয়)।"""
    step = spec.volume_step or 0.01
    lot = math.floor(lot / step + 1e-9) * step
    lot = min(lot, spec.volume_max)
    decimals = max(0, -int(math.floor(math.log10(step)))) if step < 1 else 0
    return round(lot, decimals)


def round_trip_cost_usd(spec: InstrumentSpec, lot: float, price: float,
                        cost_mult: float = 1.0) -> float:
    """এক round-trip-এর মোট খরচ (spread + দুই দিকের slippage + commission)।"""
    per_unit = (spec.spread + 2 * spec.slippage) * cost_mult
    return (per_unit * usd_per_price_unit_per_lot(spec, price) * lot
            + 2 * spec.commission_per_lot_side * lot * cost_mult)
