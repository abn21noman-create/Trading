"""Binary/Digital option-এর মৌলিক গণিত — সব জায়গায় এই একটাই সূত্র ব্যবহার হয়।"""


def breakeven(payout: float) -> float:
    """ন্যূনতম win-rate যাতে লাভ-ক্ষতি সমান হয়। payout 0.85 → 0.5405"""
    if payout <= 0:
        raise ValueError("payout must be > 0 (e.g. 0.85 for 85%)")
    return 1.0 / (1.0 + payout)


def ev_per_dollar(winrate: float, payout: float) -> float:
    """$1 স্টেকে প্রত্যাশিত লাভ/ক্ষতি (draw বাদে)। 0.536, 0.90 → +0.018"""
    return winrate * payout - (1.0 - winrate)


def min_payout_for(winrate: float) -> float:
    """এই win-rate থাকলে break-even হতে কত payout লাগবে। 0.536 → 0.866"""
    if not 0 < winrate < 1:
        raise ValueError("winrate must be in (0,1)")
    return (1.0 - winrate) / winrate


def normalize_payout(p) -> float:
    """85 বা 0.85 বা '85%' — সব 0.85 বানায়।"""
    if isinstance(p, str):
        p = float(p.strip().rstrip("%"))
    p = float(p)
    return p / 100.0 if p > 1.5 else p
