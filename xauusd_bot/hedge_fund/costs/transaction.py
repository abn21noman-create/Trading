"""
Transaction Cost Model  (সব হিসাব PRICE UNIT = ডলারে)
====================================================
"Inside the Black Box": commission + slippage + spread + market impact।
Portfolio construction-কে জানায় একটা trade-এ আনুমানিক কত খরচ হবে, যাতে
ছোট/দুর্বল signal-এ অযথা trade করে খরচে না ডুবি।
"""
from settings import CONFIG


def _spec(symbol=None):
    from instruments import offline_spec
    return offline_spec(symbol or CONFIG.data.symbol)


def round_turn_cost_price(symbol: str | None = None) -> float:
    """এক round-turn-এর spread+slippage — PRICE এককে, **symbol অনুযায়ী**
    (আগে সব symbol-এ gold-এর $0.20 spread ধরা হতো)।"""
    s = _spec(symbol)
    return s.spread + 2 * s.slippage


def cost_in_money(lot: float, symbol: str | None = None, price: float = 0.0) -> float:
    from instruments import round_trip_cost_usd
    return round_trip_cost_usd(_spec(symbol), lot, price)


def expected_edge_covers_cost(alpha_score: float, atr_price: float,
                              tp_mult: float, lot: float, symbol: str | None = None) -> bool:
    """expected gain ≈ |alpha| × TP দূরত্ব > round-trip খরচ (price এককে)?"""
    s = _spec(symbol)
    expected_gain_price = abs(alpha_score) * atr_price * tp_mult
    cost_price_equiv = round_turn_cost_price(symbol) + \
        2 * s.commission_per_lot_side / max(s.contract_size, 1e-9)
    return expected_gain_price > cost_price_equiv
