"""Sandboxed Tabular Q-Learning RL Agent (Experimental · Paper-Only · Never Live).

Safety rules:
- Trains strictly on historical training slices (zero out-of-sample leakage).
- Uses frozen greedy inference (epsilon=0) during validation and paper trading.
- NEVER places live orders and NEVER bypasses the independent RiskEngine.
- Must pass Walk-Forward Validation before it can be selected for Paper Trading.
"""

from __future__ import annotations

import random
from typing import Optional

from app.models import Bar, PromotionStatus, StrategyId, TradeIntent
from app.strategies.base import BaseStrategy, compute_rsi, compute_sma, compute_volatility

# Discrete action mapping
ACTION_HOLD = 0
ACTION_BUY = 1
ACTION_SELL = 2
ACTION_NAMES = {ACTION_HOLD: "HOLD", ACTION_BUY: "BUY", ACTION_SELL: "SELL"}


class RLSandboxStrategy(BaseStrategy):
    """Educational tabular Q-learning prototype with cost-aware, risk-penalized training."""

    strategy_id: StrategyId = "rl_sandbox"
    name_bn: str = "RL এক্সপেরিমেন্ট: Q-Learning স্যান্ডবক্স এজেন্ট"
    kind: str = "rl_experiment"
    description_bn: str = (
        "পরীক্ষামূলক ট্যাবুলার Q-Learning এজেন্ট। শুধুমাত্র ঐতিহাসিক ট্রেনিং ডেটায় শিখে এবং "
        "Walk-Forward যাচাইকরণ পাস না করা পর্যন্ত পেপার-ট্রেডিংয়ে চালু করা যায় না। "
        "কখনোই সরাসরি লাইভ অ্যাকাউন্টে চালানো হয় না।"
    )
    warmup_bars: int = 35

    def __init__(self) -> None:
        self.q_table: dict[tuple[int, int, int, int], list[float]] = {}
        self.trained: bool = False
        self.episodes_trained: int = 0
        self.promotion_status: PromotionStatus = "UNVERIFIED"
        self.last_validation_summary_bn: Optional[str] = (
            "এখনো Walk-Forward যাচাইকরণ চালানো হয়নি — আগে ব্যাকটেস্ট ও RL ল্যাবে যাচাই করুন।"
        )

    @staticmethod
    def _extract_state(closes: list[float], has_position: bool) -> tuple[int, int, int, int]:
        sma20 = compute_sma(closes, 20) or closes[-1]
        price = closes[-1]
        rel = (price - sma20) / sma20 if sma20 > 0 else 0.0
        if rel > 0.004:
            trend_bucket = 2
        elif rel < -0.004:
            trend_bucket = 0
        else:
            trend_bucket = 1

        rsi = compute_rsi(closes, 14)
        rsi_val = 50.0 if rsi is None else rsi
        if rsi_val < 36.0:
            rsi_bucket = 0
        elif rsi_val > 64.0:
            rsi_bucket = 2
        else:
            rsi_bucket = 1

        vol = compute_volatility(closes, 20)
        vol_bucket = 1 if vol > 0.011 else 0
        pos_bucket = 1 if has_position else 0
        return (trend_bucket, rsi_bucket, vol_bucket, pos_bucket)

    def _get_q(self, state: tuple[int, int, int, int]) -> list[float]:
        if state not in self.q_table:
            self.q_table[state] = [0.0, 0.0, 0.0]
        return self.q_table[state]

    def train(
        self,
        train_bars: list[Bar],
        episodes: int = 25,
        fee_bps: float = 10.0,
        slippage_bps: float = 5.0,
        alpha: float = 0.12,
        gamma: float = 0.92,
        seed: int = 42,
    ) -> dict[str, float | int]:
        """Train Q-table strictly on train_bars with transaction-cost and drawdown penalty."""
        self.q_table = {}
        rng = random.Random(seed)
        closes = [b.close for b in train_bars]
        n = len(closes)
        if n <= self.warmup_bars + 5:
            self.trained = False
            return {"episodes": 0, "states_visited": 0, "avg_reward": 0.0}

        cost_rate = (fee_bps + slippage_bps) / 10000.0
        total_ep_reward = 0.0

        for ep in range(episodes):
            epsilon = max(0.05, 0.40 * (1.0 - ep / max(1, episodes)))
            has_pos = False
            equity = 1.0
            peak = 1.0
            ep_reward = 0.0

            for t in range(self.warmup_bars, n - 1):
                state = self._extract_state(closes[: t + 1], has_pos)
                q_vals = self._get_q(state)

                # Valid actions given no-shorting rule
                valid_actions = [ACTION_HOLD, ACTION_SELL] if has_pos else [ACTION_HOLD, ACTION_BUY]
                if rng.random() < epsilon:
                    action = rng.choice(valid_actions)
                else:
                    action = max(valid_actions, key=lambda a: q_vals[a])

                next_has_pos = has_pos
                step_cost = 0.0
                if action == ACTION_BUY and not has_pos:
                    next_has_pos = True
                    step_cost = cost_rate
                elif action == ACTION_SELL and has_pos:
                    next_has_pos = False
                    step_cost = cost_rate

                price_ret = (closes[t + 1] - closes[t]) / closes[t] if closes[t] > 0 else 0.0
                # Position limited to 20% notional during reward shaping
                portfolio_ret = (0.20 * price_ret if next_has_pos else 0.0) - 0.20 * step_cost
                equity *= max(0.5, 1.0 + portfolio_ret)
                peak = max(peak, equity)
                dd = (peak - equity) / peak

                # Risk-adjusted reward: return minus quadratic drawdown penalty
                reward = (portfolio_ret * 100.0) - (dd * 2.5)
                ep_reward += reward

                next_state = self._extract_state(closes[: t + 2], next_has_pos)
                next_q = self._get_q(next_state)
                next_valid = [ACTION_HOLD, ACTION_SELL] if next_has_pos else [ACTION_HOLD, ACTION_BUY]
                max_next_q = max(next_q[a] for a in next_valid)

                q_vals[action] += alpha * (reward + gamma * max_next_q - q_vals[action])
                has_pos = next_has_pos

            total_ep_reward += ep_reward

        self.trained = True
        self.episodes_trained = episodes
        return {
            "episodes": episodes,
            "states_visited": len(self.q_table),
            "avg_reward": round(total_ep_reward / max(1, episodes), 4),
        }

    def decide(
        self,
        bars: list[Bar],
        position_qty: float,
        cash: float,
        equity: float,
    ) -> TradeIntent:
        if not self.trained:
            return TradeIntent(
                strategy_id=self.strategy_id,
                action="HOLD",
                target_fraction=0.0,
                confidence=0.0,
                reason_bn="RL স্যান্ডবক্স মডেল এখনো ট্রেন ও যাচাই করা হয়নি — নিরাপদ HOLD।",
            )

        closes = [b.close for b in bars]
        if len(closes) < self.warmup_bars:
            return TradeIntent(
                strategy_id=self.strategy_id,
                action="HOLD",
                target_fraction=0.0,
                confidence=0.1,
                reason_bn="RL স্টেট হিসাবের জন্য পর্যাপ্ত ঐতিহাসিক বার নেই।",
            )

        has_pos = position_qty > 1e-9
        state = self._extract_state(closes, has_pos)
        q_vals = self.q_table.get(state, [0.0, 0.0, 0.0])
        valid_actions = [ACTION_HOLD, ACTION_SELL] if has_pos else [ACTION_HOLD, ACTION_BUY]
        best_action = max(valid_actions, key=lambda a: q_vals[a])
        other_action = [a for a in valid_actions if a != best_action][0]
        margin = q_vals[best_action] - q_vals[other_action]

        # Require a small positive Q-advantage to avoid noisy overtrading
        if best_action != ACTION_HOLD and margin < 0.015:
            best_action = ACTION_HOLD

        confidence = min(0.85, max(0.35, 0.5 + margin * 0.5))
        indicators = {
            "q_hold": round(q_vals[ACTION_HOLD], 4),
            "q_buy": round(q_vals[ACTION_BUY], 4),
            "q_sell": round(q_vals[ACTION_SELL], 4),
            "states_learned": float(len(self.q_table)),
        }

        if best_action == ACTION_BUY:
            return TradeIntent(
                strategy_id=self.strategy_id,
                action="BUY",
                target_fraction=0.20,
                confidence=confidence,
                reason_bn=f"RL ফ্রোজেন পলিসি BUY প্রস্তাব করেছে (Q-সুবিধা {margin:+.3f}, পেপার স্যান্ডবক্স)।",
                indicators=indicators,
            )
        if best_action == ACTION_SELL:
            return TradeIntent(
                strategy_id=self.strategy_id,
                action="SELL",
                target_fraction=1.0,
                confidence=confidence,
                reason_bn=f"RL ফ্রোজেন পলিসি পজিশন ক্লোজ SELL প্রস্তাব করেছে (Q-সুবিধা {margin:+.3f})।",
                indicators=indicators,
            )
        return TradeIntent(
            strategy_id=self.strategy_id,
            action="HOLD",
            target_fraction=0.0,
            confidence=confidence,
            reason_bn=f"RL ফ্রোজেন পলিসি HOLD নির্দেশ দিয়েছে (স্টেট {state})।",
            indicators=indicators,
        )
