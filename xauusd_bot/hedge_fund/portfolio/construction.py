"""
Portfolio Construction Model  (সব হিসাব PRICE UNIT = ডলারে)
=========================================================
alpha + risk + cost — তিনটা ইনপুট মিলিয়ে চূড়ান্ত সিদ্ধান্ত:
  - কত lot কিনব/বেচব (position sizing)
  - SL ও TP কত দূরে (ATR-ভিত্তিক, price এককে)

Position sizing নীতি (risk-based):
  প্রতি ট্রেডে সর্বোচ্চ risk_per_trade % equity হারাব। SL দূরত্ব (ডলার) ও
  contract size দিয়ে সঠিক lot হিসাব করি — তাই account কখনো অস্বাভাবিক
  হারে ভাঙে না।
"""
from dataclasses import dataclass
from settings import CONFIG


@dataclass
class Order:
    direction: str       # "BUY" / "SELL"
    lot: float
    sl_price: float      # SL দূরত্ব (ডলার)
    tp_price: float      # TP দূরত্ব (ডলার)
    reason: str


def _round_lot(lot: float) -> float:
    e = CONFIG.exec
    lot = max(e.lot_min, min(e.lot_max, lot))
    steps = round(lot / e.lot_step)
    return round(steps * e.lot_step, 2)


def build_order(direction: str, equity: float, atr_price: float,
                size_multiplier: float, symbol: str | None = None) -> Order:
    """
    atr_price: বর্তমান ATR (ডলার এককে, যেমন 4.50 মানে $4.50)
    """
    r = CONFIG.risk
    sl_price = atr_price * r.atr_sl_mult   # (আগে gold-এর জন্য min $0.10 — FX-এ ভুল)
    tp_price = atr_price * r.atr_tp_mult

    # ---- risk-based sizing (per-symbol spec; আগে সব symbol-এ gold-এর 100 ধরা হতো) ----
    from instruments import offline_spec, round_lot_down
    sym = symbol or CONFIG.data.symbol
    spec = offline_spec(sym)
    risk_money = equity * r.risk_per_trade * size_multiplier
    loss_per_lot = sl_price * spec.contract_size  # USD-quoted ধরে (legacy)
    lot = round_lot_down(risk_money / loss_per_lot, spec) if loss_per_lot > 0 else 0.0
    lot = min(lot, CONFIG.exec.lot_max)
    if lot < spec.volume_min:
        lot = 0.0   # min lot-এ ঝুঁকি সীমা ছাড়ায় => trade নয় (broker 0 lot বাতিল করে)
    return Order(direction, lot, sl_price, tp_price,
                 f"{sym} risk${risk_money:.0f} sl={sl_price:.5g} tp={tp_price:.5g} lot={lot}")
