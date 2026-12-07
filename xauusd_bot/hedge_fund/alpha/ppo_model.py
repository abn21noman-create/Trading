"""
🧠 PPO Alpha (Proximal Policy Optimization) — advanced RL
========================================================
DQN-এর চেয়ে উন্নত: PPO হলো policy-gradient পদ্ধতি যা হেজ ফান্ড ও আধুনিক
RL গবেষণায় (OpenAI, A3C-LSTM trading paper) সবচেয়ে স্থিতিশীল ও জনপ্রিয়।

পার্থক্য (DQN বনাম PPO):
  - DQN: প্রতিটা action-এর "মান" (Q-value) শেখে
  - PPO: সরাসরি একটা "policy" (কোন action-এর কত সম্ভাবনা) শেখে, এবং
         clipped objective দিয়ে স্থিতিশীলভাবে আপডেট করে (হঠাৎ বড় পরিবর্তন রোধ)

ডিজাইন — যেকোনো মেশিনে চলে:
  - PyTorch থাকলে => আসল actor-critic PPO
  - না থাকলে => softmax-policy gradient (numpy, হালকা fallback)

State: market feature; Action: HOLD/LONG/SHORT; Reward: পরের bar return×pos − cost
আউটপুট: প্রতিটা সারিতে signal score (-1..+1) — alpha blend-এ যোগ হয়।
look-ahead-safe (শুধু অতীতে train)।
"""
import numpy as np
import pandas as pd

from settings import CONFIG
from features.engineering import feature_columns
from utils.logger import get_logger

log = get_logger("ppo")

try:
    import torch
    import torch.nn as nn
    import torch.nn.functional as F
    _HAS_TORCH = True
except Exception:
    _HAS_TORCH = False


if _HAS_TORCH:
    class _ActorCritic(nn.Module):
        def __init__(self, n_feat, n_actions=3, hidden=64):
            super().__init__()
            self.shared = nn.Sequential(
                nn.Linear(n_feat, hidden), nn.Tanh(),
                nn.Linear(hidden, hidden), nn.Tanh())
            self.actor = nn.Linear(hidden, n_actions)   # policy logits
            self.critic = nn.Linear(hidden, 1)          # state value

        def forward(self, x):
            h = self.shared(x)
            return self.actor(h), self.critic(h)


class PPOAlpha:
    def __init__(self, mode="auto", state_features=6, epochs=6,
                 gamma=0.95, clip=0.2, lr=3e-3):
        self.cols = feature_columns()[:state_features]
        self.epochs = epochs
        self.gamma = gamma
        self.clip = clip
        self.lr = lr
        self.n_actions = 3
        self.net = None
        self.W = None              # numpy fallback policy weights
        self.mu = None
        self.sd = None
        self.backend = None
        if mode == "auto":
            self.mode = "torch" if _HAS_TORCH else "numpy"
        else:
            self.mode = mode

    # ---------- reward (bp-scaled) ----------
    def _rewards(self, df):
        ret = df["close"].pct_change().shift(-1).fillna(0).values * 100.0
        cost = (CONFIG.cost.spread_price + CONFIG.cost.slippage_price) / \
               max(df["close"].mean(), 1e-9) * 100.0
        return ret, cost

    def _action_rewards(self, ret, cost):
        """প্রতিটা action-এর reward matrix [n, 3] (HOLD/LONG/SHORT)।"""
        R = np.zeros((len(ret), 3), dtype=np.float32)
        R[:, 1] = ret - cost
        R[:, 2] = -ret - cost
        return R

    # ---------- training ----------
    def train(self, df_feat: pd.DataFrame) -> bool:
        data = df_feat.dropna(subset=self.cols).copy()
        if len(data) < max(300, CONFIG.alpha.ml_min_train // 2):
            log.warning(f"PPO train করতে data কম ({len(data)})।")
            return False
        X = data[self.cols].values.astype(np.float32)
        self.mu = np.nanmean(X, axis=0)
        self.sd = np.nanstd(X, axis=0) + 1e-8
        Xn = np.nan_to_num((X - self.mu) / self.sd)
        ret, cost = self._rewards(data)
        R = self._action_rewards(ret, cost)

        if self.mode == "torch" and _HAS_TORCH:
            if self._train_torch(Xn, R):
                return True
        return self._train_numpy(Xn, R)

    def _train_torch(self, Xn, R):
        try:
            net = _ActorCritic(Xn.shape[1], self.n_actions)
            opt = torch.optim.Adam(net.parameters(), lr=self.lr)
            X = torch.tensor(Xn)
            Rt = torch.tensor(R)

            # discounted return-to-go (reward-to-go হিসেবে value target)
            n = len(Xn)
            # baseline rollout: প্রতিটা state-এ best action-এর reward দিয়ে value আঁকি
            with torch.no_grad():
                logits0, _ = net(X)
                probs0 = F.softmax(logits0, dim=1)
                old_logp = torch.log((probs0 *
                              F.one_hot(probs0.argmax(1), 3)).sum(1) + 1e-9)

            for ep in range(self.epochs):
                logits, value = net(X)
                probs = F.softmax(logits, dim=1)
                # expected reward under policy (সব action-এর reward জানা => পূর্ণ তথ্য)
                exp_r = (probs * Rt).sum(dim=1)
                value = value.squeeze(-1)
                advantage = (exp_r - value).detach()

                # PPO clipped objective (policy-এর log-prob ব্যবহার করে)
                a_best = Rt.argmax(dim=1)
                logp = torch.log((probs * F.one_hot(a_best, 3)).sum(1) + 1e-9)
                ratio = torch.exp(logp - old_logp)
                s1 = ratio * advantage
                s2 = torch.clamp(ratio, 1 - self.clip, 1 + self.clip) * advantage
                policy_loss = -torch.min(s1, s2).mean()
                value_loss = F.mse_loss(value, exp_r.detach())
                entropy = -(probs * torch.log(probs + 1e-9)).sum(1).mean()
                loss = policy_loss + 0.5 * value_loss - 0.01 * entropy

                opt.zero_grad(); loss.backward(); opt.step()
                old_logp = logp.detach()

            self.net = net
            self.backend = "ppo-torch"
            log.info(f"PPO train (torch actor-critic) | samples={len(Xn)} "
                     f"| epochs={self.epochs}")
            return True
        except Exception as e:
            log.warning(f"PPO torch ব্যর্থ ({e}) — numpy fallback।")
            return False

    def _train_numpy(self, Xn, R):
        """softmax-policy gradient (হালকা)। W: [n_feat, 3]।"""
        rng = np.random.default_rng(0)
        nf = Xn.shape[1]
        W = rng.normal(0, 0.01, (nf, self.n_actions)).astype(np.float32)
        lr = 0.05
        for ep in range(self.epochs * 3):
            logits = Xn @ W
            logits -= logits.max(axis=1, keepdims=True)
            e = np.exp(logits)
            probs = e / (e.sum(axis=1, keepdims=True) + 1e-9)
            # policy gradient: ∇ = X^T ((reward-weighted) (onehot_best - probs))
            a_best = R.argmax(axis=1)
            onehot = np.eye(self.n_actions)[a_best]
            adv = (R * probs).sum(axis=1, keepdims=True)
            grad = Xn.T @ ((onehot - probs) * (R.max(axis=1, keepdims=True) - adv))
            W += lr * grad / len(Xn)
        self.W = W
        self.backend = "ppo-numpy"
        log.info(f"PPO train (numpy policy-gradient) | samples={len(Xn)}")
        return True

    # ---------- prediction ----------
    def signal(self, df_feat: pd.DataFrame) -> pd.Series:
        if self.backend is None:
            return pd.Series(0.0, index=df_feat.index)
        X = df_feat[self.cols].fillna(0).values.astype(np.float32)
        Xn = np.nan_to_num((X - self.mu) / self.sd)

        if self.backend == "ppo-torch" and self.net is not None:
            self.net.eval()
            with torch.no_grad():
                logits, _ = self.net(torch.tensor(Xn))
                probs = F.softmax(logits, dim=1).numpy()
        else:
            logits = Xn @ self.W
            logits -= logits.max(axis=1, keepdims=True)
            e = np.exp(logits)
            probs = e / (e.sum(axis=1, keepdims=True) + 1e-9)

        score = probs[:, 1] - probs[:, 2]      # P(long) - P(short)
        return pd.Series(np.tanh(score * 3), index=df_feat.index)
