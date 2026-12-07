"""
Transaction Cost Model  (সব হিসাব PRICE UNIT = ডলারে)
====================================================
"Inside the Black Box": commission + slippage + spread + market impact।
Portfolio construction-কে জানায় একটা trade-এ আনুমানিক কত খরচ হবে, যাতে
ছোট/দুর্বল signal-এ অযথা trade করে খরচে না ডুবি।
"""
from settings import CONFIG


def round_turn_cost_price() -> float:
    """এক round-turn trade-এর spread+slippage খরচ — PRICE এককে (ডলার)।"""
    c = CONFIG.cost
    # spread একবার লাগে + ঢুকতে/বেরোতে slippage (২ দিক)
    return c.spread_price + 2 * c.slippage_price


def cost_in_money(lot: float) -> float:
    """এক trade-এর মোট খরচ টাকায় (spread+slippage এর মূল্য + commission)।"""
    c = CONFIG.cost
    spread_slip = round_turn_cost_price() * c.contract_size * lot
    commission = c.commission_per_lot * lot
    return spread_slip + commission


def expected_edge_covers_cost(alpha_score: float, atr_price: float,
                              tp_mult: float, lot: float) -> bool:
    """
    আনুমানিক expected লাভ trade খরচকে ছাড়িয়ে যায় কিনা যাচাই (price এককে)।
    expected gain ≈ |alpha| * TP দূরত্ব। খরচ < gain হলেই trade যুক্তিযুক্ত।
    """
    c = CONFIG.cost
    expected_gain_price = abs(alpha_score) * atr_price * tp_mult
    cost_price_equiv = round_turn_cost_price() + \
        (c.commission_per_lot / max(c.contract_size, 1e-9))  # commission->price/oz
    return expected_gain_price > cost_price_equiv
