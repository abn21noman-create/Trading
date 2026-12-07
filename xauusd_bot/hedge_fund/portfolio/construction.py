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
                size_multiplier: float) -> Order:
    """
    atr_price: বর্তমান ATR (ডলার এককে, যেমন 4.50 মানে $4.50)
    """
    r = CONFIG.risk
    c = CONFIG.cost
    sl_price = max(0.10, atr_price * r.atr_sl_mult)   # নূন্যতম $0.10
    tp_price = max(0.10, atr_price * r.atr_tp_mult)

    # ---- risk-based sizing ----
    risk_money = equity * r.risk_per_trade * size_multiplier
    # SL hit হলে ক্ষতি = sl_price * contract_size * lot
    loss_per_lot = sl_price * c.contract_size
    if loss_per_lot <= 0:
        lot = CONFIG.exec.lot_min
    else:
        lot = risk_money / loss_per_lot

    lot = _round_lot(lot)
    return Order(direction, lot, sl_price, tp_price,
                 f"risk${risk_money:.0f} sl=${sl_price:.2f} tp=${tp_price:.2f} lot={lot}")
