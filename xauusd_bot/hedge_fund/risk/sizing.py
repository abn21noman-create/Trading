"""
Position Sizing (per-symbol, risk-based, কখনো সীমার বেশি ঝুঁকি নয়)
=================================================================
lot = ঝুঁকির টাকা / (১ lot-এ SL hit হলে ক্ষতি)

নিয়ম (MQL5 community-র প্রচলিত ও নিরাপদ পদ্ধতি):
  1. ১ lot-এ ক্ষতি = SL দূরত্ব × contract size (quote currency → USD)
     live-এ সম্ভব হলে MT5 `order_calc_profit` দিয়ে broker-এর আসল হিসাব।
  2. lot-কে volume_step-এ **নিচের দিকে** round করি।
  3. volume_min-এর চেয়ে কম হলে trade **skip** (আগের কোড জোর করে min lot
     নিত => ছোট account-এ ঝুঁকি সীমা ছাড়াত)।
  4. শেষে আবার যাচাই: আসল ঝুঁকি > hard cap হলে skip।
"""
from __future__ import annotations

from dataclasses import dataclass

from instruments import InstrumentSpec, round_lot_down, usd_per_price_unit_per_lot


@dataclass
class SizeResult:
    lot: float
    risk_usd: float          # এই lot-এ SL hit হলে আনুমানিক ক্ষতি (খরচ বাদে)
    ok: bool
    reason: str


def loss_per_lot_usd(spec: InstrumentSpec, entry: float, sl_distance: float,
                     mt5=None, direction: str = "BUY") -> float:
    """১.০০ lot-এ SL hit হলে কত USD ক্ষতি।"""
    if mt5 is not None:
        try:
            if direction == "BUY":
                otype, sl = mt5.ORDER_TYPE_BUY, entry - sl_distance
            else:
                otype, sl = mt5.ORDER_TYPE_SELL, entry + sl_distance
            p = mt5.order_calc_profit(otype, spec.symbol, 1.0, entry, sl)
            if p is not None and p < 0:
                return -float(p)
        except Exception:
            pass
    return sl_distance * usd_per_price_unit_per_lot(spec, entry)


def size_position(equity: float, risk_frac: float, sl_distance: float,
                  entry: float, spec: InstrumentSpec, max_risk_usd: float | None = None,
                  mt5=None, direction: str = "BUY") -> SizeResult:
    if equity <= 0 or risk_frac <= 0:
        return SizeResult(0.0, 0.0, False, "equity/risk 0")
    if sl_distance <= 0 or entry <= 0:
        return SizeResult(0.0, 0.0, False, "SL দূরত্ব অবৈধ")
    min_stop = spec.stops_level_points * spec.tick_size
    if min_stop and sl_distance < min_stop:
        return SizeResult(0.0, 0.0, False,
                          f"SL ({sl_distance}) broker-এর ন্যূনতম ({min_stop})-এর কম")
    risk_money = equity * risk_frac
    if max_risk_usd is not None:
        risk_money = min(risk_money, max_risk_usd)
    lpl = loss_per_lot_usd(spec, entry, sl_distance, mt5, direction)
    if lpl <= 0:
        return SizeResult(0.0, 0.0, False, "loss-per-lot হিসাব ব্যর্থ")
    lot = round_lot_down(risk_money / lpl, spec)
    if lot < spec.volume_min:
        return SizeResult(0.0, spec.volume_min * lpl, False,
                          f"min lot ({spec.volume_min}) নিলেও ঝুঁকি "
                          f"${spec.volume_min * lpl:.2f} > সীমা ${risk_money:.2f} — skip")
    actual = lot * lpl
    hard_cap = max_risk_usd if max_risk_usd is not None else equity * risk_frac
    if actual > hard_cap * 1.0001:
        return SizeResult(0.0, actual, False, f"ঝুঁকি ${actual:.2f} > cap ${hard_cap:.2f}")
    return SizeResult(lot, actual, True,
                      f"lot={lot} risk=${actual:.2f} (লক্ষ্য ${risk_money:.2f})")
