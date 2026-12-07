"""
Honest Backtester v2 (per-symbol cost, bar-level equity, next-bar fill)
=======================================================================
আগের engine-এর যে সমস্যাগুলো এখানে ঠিক করা হয়েছে:
  - সব symbol-এ gold-এর contract/spread  → instruments.py থেকে per-symbol spec
  - drawdown fold-শেষে মাপা হতো          → প্রতি bar-এ mark-to-market equity
  - forming bar-এ signal                  → bar i বন্ধ হলে signal, bar i+1 open-এ fill
  - min lot জোর করে নেওয়া                 → সীমার বেশি ঝুঁকি হলে trade skip
  - SL ও TP একই bar-এ ছুঁলে TP ধরা         → সবসময় SL আগে (worst case)
  - gap হলে stop দামে fill                 → gap হলে open দামে (বেশি ক্ষতি)
  - দৈনিক trade সীমা/daily loss/max DD      → সব backtest-এও প্রয়োগ
  - DSR-এ trial সংখ্যা = fold সংখ্যা       → আসল trial সংখ্যা + PBO (CSCV)
"""
from __future__ import annotations

import itertools
import math
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from instruments import InstrumentSpec, usd_per_price_unit_per_lot
from risk.sizing import size_position
from strategy.trend import StrategyParams, compute_signals


@dataclass
class BTConfig:
    initial_capital: float = 5000.0
    risk_frac: float = 0.0025          # প্রতি trade-এ equity-র 0.25% ঝুঁকি
    max_risk_usd: float | None = None  # hard cap (None = শুধু risk_frac)
    cost_mult: float = 1.0             # 2.0 = দ্বিগুণ খরচ stress test
    max_trades_per_day: int = 3
    daily_loss_limit: float = 0.02     # দিনে 2% লস => সেদিন আর নতুন trade নয়
    max_dd_stop: float = 0.10          # 10% drawdown => সব বন্ধ (halt)


@dataclass
class BTResult:
    equity: pd.Series                  # প্রতি bar-এর equity (mark-to-market)
    trades: list = field(default_factory=list)
    skipped: int = 0
    halted: bool = False


def _cost_side_usd(spec: InstrumentSpec, lot: float, price: float, mult: float) -> float:
    per_unit = (spec.spread / 2 + spec.slippage) * mult
    return per_unit * usd_per_price_unit_per_lot(spec, price) * lot + \
        spec.commission_per_lot_side * lot * mult


def run_backtest(df: pd.DataFrame, spec: InstrumentSpec, params: StrategyParams,
                 cfg: BTConfig | None = None, start: int = 0, end: int | None = None,
                 signals: pd.DataFrame | None = None) -> BTResult:
    """df-এর [start, end) অংশে trade করে (signal পুরো আগের ইতিহাস দেখে — causal)।"""
    cfg = cfg or BTConfig()
    end = len(df) if end is None else min(end, len(df))
    sig = signals if signals is not None else compute_signals(
        df, params, spec.session_hours_utc)
    o = df["open"].to_numpy(float); h = df["high"].to_numpy(float)
    l = df["low"].to_numpy(float); c = df["close"].to_numpy(float)
    days = pd.to_datetime(df["time"], utc=True).dt.floor("D").to_numpy()
    a = sig["atr"].to_numpy(float)
    le = sig["long_entry"].to_numpy(); se = sig["short_entry"].to_numpy()
    lx = sig["long_exit"].to_numpy(); sx = sig["short_exit"].to_numpy()

    cash = cfg.initial_capital
    peak = cash
    pos = 0; lot = 0.0; entry = 0.0; stop = 0.0; entry_i = 0; risk_usd = 0.0
    pending = None                     # ("open", dir, sl_dist) / ("close",)
    eq = np.full(end - start, np.nan)
    trades = []; skipped = 0; halted = False
    cur_day = None; day_start_eq = cash; day_trades = 0

    def close_pos(i, px, why):
        nonlocal cash, pos, lot
        usdpp = usd_per_price_unit_per_lot(spec, px)
        pnl = pos * (px - entry) * usdpp * lot
        cost = _cost_side_usd(spec, lot, px, cfg.cost_mult)
        cash += pnl - cost
        trades.append({"entry_i": entry_i, "exit_i": i, "dir": pos, "lot": lot,
                       "entry": entry, "exit": px, "pnl": pnl - cost - entry_cost_hold[0],
                       "risk_usd": risk_usd, "why": why})
        pos = 0; lot = 0.0

    entry_cost_hold = [0.0]

    for i in range(start, end):
        # ---- নতুন দিন ----
        if days[i] != cur_day:
            cur_day = days[i]
            mtm = cash + (pos * (c[i - 1] - entry) * usd_per_price_unit_per_lot(spec, c[i - 1]) * lot
                          if pos and i > 0 else 0.0)
            day_start_eq = mtm; day_trades = 0

        # ---- bar i open: আগের bar-এর সিদ্ধান্ত কার্যকর ----
        if pending is not None:
            if pending[0] == "close" and pos:
                close_pos(i, o[i], pending[1])
            elif pending[0] == "open" and not pos and not halted:
                d, sl_dist = pending[1], pending[2]
                mtm_eq = cash
                sz = size_position(mtm_eq, cfg.risk_frac, sl_dist, o[i], spec,
                                   cfg.max_risk_usd, direction="BUY" if d > 0 else "SELL")
                if sz.ok:
                    pos, lot, entry, entry_i, risk_usd = d, sz.lot, o[i], i, sz.risk_usd
                    stop = entry - d * sl_dist
                    ec = _cost_side_usd(spec, lot, o[i], cfg.cost_mult)
                    cash -= ec; entry_cost_hold[0] = ec
                    day_trades += 1
                else:
                    skipped += 1
            pending = None

        # ---- bar i চলাকালীন: stop hit? (gap হলে open দামে) ----
        if pos == 1 and l[i] <= stop:
            close_pos(i, min(o[i], stop) if o[i] < stop else stop, "stop")
        elif pos == -1 and h[i] >= stop:
            close_pos(i, max(o[i], stop) if o[i] > stop else stop, "stop")

        # ---- bar i close: mark-to-market ----
        usdpp = usd_per_price_unit_per_lot(spec, c[i])
        m = cash + (pos * (c[i] - entry) * usdpp * lot if pos else 0.0)
        eq[i - start] = m
        peak = max(peak, m)
        if not halted and peak > 0 and (peak - m) / peak >= cfg.max_dd_stop:
            halted = True
            if pos:
                pending = ("close", "max_dd")
            continue

        # ---- bar i close: পরের bar-এর সিদ্ধান্ত ----
        if pos == 1:
            if np.isfinite(a[i]):
                stop = max(stop, c[i] - params.stop_atr * a[i])
            if lx[i] or se[i]:
                pending = ("close", "signal")
        elif pos == -1:
            if np.isfinite(a[i]):
                stop = min(stop, c[i] + params.stop_atr * a[i])
            if sx[i] or le[i]:
                pending = ("close", "signal")
        elif not halted and i + 1 < end:
            daily_ok = (day_start_eq <= 0 or
                        (day_start_eq - m) / day_start_eq < cfg.daily_loss_limit)
            count_ok = cfg.max_trades_per_day <= 0 or day_trades < cfg.max_trades_per_day
            if daily_ok and count_ok and np.isfinite(a[i]) and a[i] > 0:
                if le[i]:
                    pending = ("open", 1, params.stop_atr * a[i])
                elif se[i]:
                    pending = ("open", -1, params.stop_atr * a[i])

    if pos:  # শেষে খোলা থাকলে শেষ close-এ বন্ধ
        close_pos(end - 1, c[end - 1], "end")
        eq[-1] = cash
    idx = pd.to_datetime(df["time"].iloc[start:end], utc=True)
    return BTResult(pd.Series(eq, index=pd.DatetimeIndex(idx)), trades, skipped, halted)


# ───────────────────────────── metrics ─────────────────────────────
def daily_returns(equity: pd.Series) -> pd.Series:
    e = equity.dropna()
    if e.empty:
        return pd.Series(dtype=float)
    d = e.groupby(pd.to_datetime(e.index, utc=True).floor("D")).last()
    first = e.iloc[0]
    return pd.concat([pd.Series([first]), d]).pct_change().dropna().iloc[:]


def stats(res: BTResult, initial: float) -> dict:
    e = res.equity.dropna()
    pnls = [t["pnl"] for t in res.trades]
    r = daily_returns(e)
    sh = float(r.mean() / r.std() * math.sqrt(252)) if len(r) > 2 and r.std() > 0 else 0.0
    gains = sum(p for p in pnls if p > 0); losses = -sum(p for p in pnls if p < 0)
    dd = float(((e - e.cummax()) / e.cummax()).min()) if len(e) else 0.0
    rr = [t["pnl"] / t["risk_usd"] for t in res.trades if t["risk_usd"] > 0]
    return {
        "final": float(e.iloc[-1]) if len(e) else initial,
        "return": float(e.iloc[-1] / initial - 1) if len(e) else 0.0,
        "sharpe_daily_ann": sh,
        "max_dd_bar": dd,
        "trades": len(pnls),
        "win_rate": (sum(1 for p in pnls if p > 0) / len(pnls)) if pnls else 0.0,
        "profit_factor": (gains / losses) if losses > 0 else (float("inf") if gains > 0 else 0.0),
        "avg_R": float(np.mean(rr)) if rr else 0.0,
        "max_risk_usd": float(max((t["risk_usd"] for t in res.trades), default=0.0)),
        "skipped": res.skipped,
        "halted": res.halted,
        "days": int(len(r)),
    }


def _norm_cdf(x):
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def _norm_ppf(p):
    # Acklam approximation
    a = [-3.969683028665376e+01, 2.209460984245205e+02, -2.759285104469687e+02,
         1.383577518672690e+02, -3.066479806614716e+01, 2.506628277459239e+00]
    b = [-5.447609879822406e+01, 1.615858368580409e+02, -1.556989798598866e+02,
         6.680131188771972e+01, -1.328068155288572e+01]
    cc = [-7.784894002430293e-03, -3.223964580411365e-01, -2.400758277161838e+00,
          -2.549732539343734e+00, 4.374664141464968e+00, 2.938163982698783e+00]
    d = [7.784695709041462e-03, 3.224671290700398e-01, 2.445134137142996e+00,
         3.754408661907416e+00]
    p = min(max(p, 1e-12), 1 - 1e-12)
    if p < 0.02425:
        q = math.sqrt(-2 * math.log(p))
        return (((((cc[0]*q+cc[1])*q+cc[2])*q+cc[3])*q+cc[4])*q+cc[5]) / \
               ((((d[0]*q+d[1])*q+d[2])*q+d[3])*q+1)
    if p > 1 - 0.02425:
        return -_norm_ppf(1 - p)
    q = p - 0.5; r = q * q
    return (((((a[0]*r+a[1])*r+a[2])*r+a[3])*r+a[4])*r+a[5])*q / \
           (((((b[0]*r+b[1])*r+b[2])*r+b[3])*r+b[4])*r+1)


def deflated_sharpe(returns: pd.Series, trial_sharpes: list[float], n_trials: int) -> float:
    """
    Bailey & López de Prado (2014) DSR। returns = নির্বাচিত strategy-র দৈনিক return;
    trial_sharpes = সব trial-এর (non-annualized) Sharpe; n_trials = মোট চেষ্টা।
    """
    r = returns.dropna()
    T = len(r)
    if T < 5 or r.std() == 0:
        return 0.0
    sr = r.mean() / r.std()
    var_sr = float(np.var(trial_sharpes, ddof=1)) if len(trial_sharpes) > 1 else 1.0 / T
    g = 0.5772156649
    N = max(2, n_trials)
    sr0 = math.sqrt(max(var_sr, 1e-12)) * ((1 - g) * _norm_ppf(1 - 1 / N) +
                                           g * _norm_ppf(1 - 1 / (N * math.e)))
    skew = float(r.skew()) if T > 3 else 0.0
    kurt = float(r.kurt() + 3) if T > 3 else 3.0
    denom = math.sqrt(max(1e-12, 1 - skew * sr + (kurt - 1) / 4 * sr ** 2))
    return _norm_cdf((sr - sr0) * math.sqrt(T - 1) / denom)


def pbo_cscv(ret_matrix: pd.DataFrame, n_blocks: int = 8) -> float:
    """
    Probability of Backtest Overfitting (Bailey et al. 2015, CSCV)।
    ret_matrix: সারি = দিন, কলাম = trial (config)। ~0.5+ => selection মূলত noise।
    """
    m = ret_matrix.dropna(how="all").fillna(0.0)
    if len(m) < n_blocks * 2 or m.shape[1] < 2:
        return float("nan")
    blocks = np.array_split(np.arange(len(m)), n_blocks)
    logits = []
    for comb in itertools.combinations(range(n_blocks), n_blocks // 2):
        is_idx = np.concatenate([blocks[k] for k in comb])
        oos_idx = np.concatenate([blocks[k] for k in range(n_blocks) if k not in comb])
        is_m, oos_m = m.iloc[is_idx], m.iloc[oos_idx]
        is_sr = is_m.mean() / is_m.std().replace(0, np.nan)
        oos_sr = oos_m.mean() / oos_m.std().replace(0, np.nan)
        if is_sr.isna().all():
            continue
        best = is_sr.fillna(-np.inf).idxmax()
        rank = oos_sr.fillna(-np.inf).rank(pct=True)[best]
        rank = min(max(rank, 1e-6), 1 - 1e-6)
        logits.append(math.log(rank / (1 - rank)))
    if not logits:
        return float("nan")
    return float(np.mean(np.array(logits) <= 0))


# ───────────────────────── walk-forward ─────────────────────────
def walk_forward(df: pd.DataFrame, spec: InstrumentSpec, grid, cfg: BTConfig,
                 train: int, test: int, embargo: int = 10, end: int | None = None,
                 min_trades: int = 5) -> dict:
    """
    প্রতি fold-এ train অংশে grid-এর সব config চালিয়ে সেরা (daily Sharpe) বাছাই,
    তারপর embargo-র পরের test অংশে শুধু সেটা চালাই। test-এর equity জোড়া দিয়ে
    out-of-sample curve। মোট trial = len(grid)।
    """
    end = len(df) if end is None else end
    sigs = {p: compute_signals(df, p, spec.session_hours_utc) for p in grid}
    folds = []; oos_parts = []; oos_trades = []
    s = 0; capital = cfg.initial_capital
    while s + train + embargo + test <= end:
        tr_a, tr_b = s, s + train
        te_a, te_b = tr_b + embargo, tr_b + embargo + test
        best_p, best_score = None, -np.inf
        for p in grid:
            r = run_backtest(df, spec, p, cfg, tr_a, tr_b, sigs[p])
            st = stats(r, cfg.initial_capital)
            score = st["sharpe_daily_ann"] if st["trades"] >= min_trades else -np.inf
            if score > best_score:
                best_p, best_score = p, score
        if best_p is None:
            best_p = grid[0]
        fold_cfg = BTConfig(**{**cfg.__dict__, "initial_capital": capital})
        r = run_backtest(df, spec, best_p, fold_cfg, te_a, te_b, sigs[best_p])
        st = stats(r, capital)
        folds.append({"fold": len(folds) + 1, "chosen": best_p.label(),
                      "train_sharpe": best_score, "test_return": st["return"],
                      "test_trades": st["trades"]})
        oos_parts.append(r.equity); oos_trades += r.trades
        capital = float(r.equity.dropna().iloc[-1])
        s += test
    if not oos_parts:
        return {"folds": [], "stats": None, "equity": pd.Series(dtype=float)}
    eq = pd.concat(oos_parts)
    res = BTResult(eq, oos_trades, 0, False)
    return {"folds": folds, "stats": stats(res, cfg.initial_capital), "equity": eq,
            "last_choice": folds[-1]["chosen"]}
