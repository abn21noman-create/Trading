"""
Performance Metrics
===================
হেজ ফান্ড যে সংখ্যাগুলো দেখে: Sharpe, Sortino, Max Drawdown, CAGR,
Win-rate, Profit Factor, এবং Deflated Sharpe Ratio (overfitting সংশোধন)।
"""
import numpy as np
import pandas as pd


def _ann_factor(bars_per_year: float) -> float:
    return np.sqrt(bars_per_year)


def sharpe(returns: pd.Series, bars_per_year: float = 252 * 96) -> float:
    r = returns.dropna()
    if r.std() == 0 or len(r) < 2:
        return 0.0
    return (r.mean() / r.std()) * _ann_factor(bars_per_year)


def sortino(returns: pd.Series, bars_per_year: float = 252 * 96) -> float:
    r = returns.dropna()
    downside = r[r < 0]
    if downside.std() == 0 or len(r) < 2:
        return 0.0
    return (r.mean() / downside.std()) * _ann_factor(bars_per_year)


def max_drawdown(equity: pd.Series) -> float:
    roll_max = equity.cummax()
    dd = (equity - roll_max) / roll_max
    return dd.min()


def profit_factor(trade_pnls: list[float]) -> float:
    gains = sum(p for p in trade_pnls if p > 0)
    losses = -sum(p for p in trade_pnls if p < 0)
    if losses == 0:
        return float("inf") if gains > 0 else 0.0
    return gains / losses


def win_rate(trade_pnls: list[float]) -> float:
    if not trade_pnls:
        return 0.0
    return sum(1 for p in trade_pnls if p > 0) / len(trade_pnls)


def deflated_sharpe(observed_sharpe: float, n_trials: int,
                    n_obs: int, skew: float = 0.0, kurt: float = 3.0) -> float:
    """
    Deflated Sharpe Ratio (Bailey & López de Prado)।
    বহু strategy পরীক্ষা করলে সবচেয়ে ভালোটা ভাগ্যক্রমেও ভালো দেখাতে পারে;
    DSR সেই selection bias সংশোধন করে একটা probability (0..1) দেয়।
    1-এর কাছে = বিশ্বাসযোগ্য, 0-এর কাছে = সম্ভবত overfit।
    """
    from math import sqrt, log, erf
    if n_obs < 2 or n_trials < 1:
        return 0.0
    # expected max sharpe under null (multiple testing)
    euler = 0.5772156649
    z1 = (1 - euler) * _norm_ppf(1 - 1.0 / n_trials)
    z2 = euler * _norm_ppf(1 - 1.0 / (n_trials * np.e))
    sr0 = (z1 + z2)  # expected max of N(0,1) trials (approx, per-bar units≈small)
    sr0 = sr0 / sqrt(n_obs)  # scale to per-observation sharpe magnitude
    # variance of sharpe estimator (with skew/kurtosis correction)
    denom = sqrt(max(1e-9, 1 - skew * observed_sharpe +
                     (kurt - 1) / 4 * observed_sharpe**2))
    stat = (observed_sharpe - sr0) * sqrt(n_obs - 1) / denom
    return _norm_cdf(stat)


def _norm_cdf(x: float) -> float:
    from math import erf, sqrt
    return 0.5 * (1 + erf(x / sqrt(2)))


def _norm_ppf(p: float) -> float:
    """inverse normal CDF (Acklam approximation)।"""
    if p <= 0:
        return -10.0
    if p >= 1:
        return 10.0
    a = [-3.969683028665376e+01, 2.209460984245205e+02, -2.759285104469687e+02,
         1.383577518672690e+02, -3.066479806614716e+01, 2.506628277459239e+00]
    b = [-5.447609879822406e+01, 1.615858368580409e+02, -1.556989798598866e+02,
         6.680131188771972e+01, -1.328068155288572e+01]
    c = [-7.784894002430293e-03, -3.223964580411365e-01, -2.400758277161838e+00,
         -2.549732539343734e+00, 4.374664141464968e+00, 2.938163982698783e+00]
    d = [7.784695709041462e-03, 3.224671290700398e-01, 2.445134137142996e+00,
         3.754408661907416e+00]
    plow, phigh = 0.02425, 1 - 0.02425
    if p < plow:
        q = (-2 * np.log(p)) ** 0.5
        return (((((c[0]*q+c[1])*q+c[2])*q+c[3])*q+c[4])*q+c[5]) / \
               ((((d[0]*q+d[1])*q+d[2])*q+d[3])*q+1)
    if p > phigh:
        q = (-2 * np.log(1 - p)) ** 0.5
        return -(((((c[0]*q+c[1])*q+c[2])*q+c[3])*q+c[4])*q+c[5]) / \
                ((((d[0]*q+d[1])*q+d[2])*q+d[3])*q+1)
    q = p - 0.5
    r = q * q
    return (((((a[0]*r+a[1])*r+a[2])*r+a[3])*r+a[4])*r+a[5])*q / \
           (((((b[0]*r+b[1])*r+b[2])*r+b[3])*r+b[4])*r+1)


def summarize(equity: pd.Series, returns: pd.Series, trade_pnls: list[float],
              bars_per_year: float = 252 * 96, n_trials: int = 1) -> dict:
    sr = sharpe(returns, bars_per_year)
    total_ret = equity.iloc[-1] / equity.iloc[0] - 1 if len(equity) else 0.0
    return {
        "total_return": total_ret,
        "sharpe": sr,
        "sortino": sortino(returns, bars_per_year),
        "max_drawdown": max_drawdown(equity) if len(equity) else 0.0,
        "win_rate": win_rate(trade_pnls),
        "profit_factor": profit_factor(trade_pnls),
        "num_trades": len(trade_pnls),
        "deflated_sharpe_prob": deflated_sharpe(sr, n_trials, max(2, len(returns))),
    }
