"""
🤖 Reinforcement Learning Alpha (Q-Learning / DQN)
==================================================
২০২৬-এ হেজ ফান্ড (Citadel, Two Sigma) RL দিয়ে trading policy শেখায়
(arxiv A3C-LSTM, DQN/PPO গবেষণা)। RL supervised ML থেকে আলাদা: এটা
"কোন অবস্থায় কী action নিলে ভবিষ্যতে সবচেয়ে বেশি reward" তা শেখে।

এখানে:
  - State  : বর্তমান market feature (RSI, MACD, momentum, regime...) — discretized
  - Action : 0=HOLD, 1=LONG(buy ঝোঁক), 2=SHORT(sell ঝোঁক)
  - Reward : পরবর্তী bar-এর return × position − transaction cost
  - শেখা   : Q-learning (টেবিল) — হালকা, যেকোনো মেশিনে চলে
             PyTorch থাকলে => Deep Q-Network (DQN) — বেশি শক্তিশালী

আউটপুট: প্রতিটা সারিতে একটা signal score (-1..+1) যা alpha blend-এ যোগ হয়।
look-ahead-safe: শুধু অতীত data-তে train, reward ভবিষ্যৎ থেকে কিন্তু
training-এই সীমাবদ্ধ (live-এ পরের bar দেখে না)।
"""
import numpy as np
import pandas as pd

from settings import CONFIG
from features.engineering import feature_columns
from utils.logger import get_logger

log = get_logger("rl")

try:
    import torch
    import torch.nn as nn
    _HAS_TORCH = True
except Exception:
    _HAS_TORCH = False


# ----------------------------------------------------------------------
#  State discretization (Q-table-এর জন্য feature -> bucket)
# ----------------------------------------------------------------------
def _discretize(values: np.ndarray, bins: int = 5) -> np.ndarray:
    """প্রতিটা feature কে bins সংখ্যক bucket-এ ভাগ করে (quantile-based)।"""
    out = np.zeros_like(values, dtype=int)
    for j in range(values.shape[1]):
        col = values[:, j]
        try:
            edges = np.quantile(col[~np.isnan(col)], np.linspace(0, 1, bins + 1)[1:-1])
            out[:, j] = np.digitize(col, edges)
        except Exception:
            out[:, j] = 0
    return out


# ----------------------------------------------------------------------
#  DQN network (PyTorch থাকলে)
# ----------------------------------------------------------------------
if _HAS_TORCH:
    class _DQN(nn.Module):
        def __init__(self, n_feat, n_actions=3, hidden=64):
            super().__init__()
            self.net = nn.Sequential(
                nn.Linear(n_feat, hidden), nn.ReLU(),
                nn.Linear(hidden, hidden), nn.ReLU(),
                nn.Linear(hidden, n_actions))

        def forward(self, x):
            return self.net(x)


class RLAlpha:
    def __init__(self, mode: str = "auto", state_features: int = 5,
                 bins: int = 5, episodes: int = 8, gamma: float = 0.95):
        """
        mode: "auto" (torch থাকলে DQN, নাহলে Q-table) / "qtable" / "dqn"
        """
        self.cols = feature_columns()[:state_features]   # হালকা রাখতে কয়েকটা feature
        self.bins = bins
        self.episodes = episodes
        self.gamma = gamma
        self.eps = 0.15                  # exploration
        self.lr = 0.1
        self.n_actions = 3
        self.qtable = {}                 # state-tuple -> [q_hold, q_long, q_short]
        self.dqn = None
        self.mu = None
        self.sd = None
        self.backend = None
        if mode == "auto":
            self.mode = "dqn" if _HAS_TORCH else "qtable"
        else:
            self.mode = mode

    # ---------- helper ----------
    def _rewards(self, df):
        """
        পরবর্তী bar return (action প্রয়োগের ফল)।
        ছোট %-return-কে scale করি (×100, অর্থাৎ "প্রতি bar শতকরা") যাতে
        Q-value অর্থবহ হয় ও softmax স্পষ্ট signal দেয়।
        """
        ret = df["close"].pct_change().shift(-1).fillna(0).values * 100.0
        cost = (CONFIG.cost.spread_price + CONFIG.cost.slippage_price) / \
               max(df["close"].mean(), 1e-9) * 100.0   # একই scale-এ cost
        return ret, cost

    # ---------- training ----------
    def train(self, df_feat: pd.DataFrame) -> bool:
        data = df_feat.dropna(subset=self.cols).copy()
        if len(data) < max(300, CONFIG.alpha.ml_min_train // 2):
            log.warning(f"RL train করতে data কম ({len(data)})।")
            return False
        if self.mode == "dqn" and _HAS_TORCH:
            ok = self._train_dqn(data)
            if ok:
                return True
            # fail হলে q-table fallback
        return self._train_qtable(data)

    def _train_qtable(self, data):
        X = data[self.cols].values
        states = _discretize(X, self.bins)
        ret, cost = self._rewards(data)
        rng = np.random.default_rng(42)
        n = len(states)

        for ep in range(self.episodes):
            for t in range(n - 1):
                s = tuple(states[t])
                q = self.qtable.setdefault(s, [0.0, 0.0, 0.0])
                # epsilon-greedy
                if rng.random() < self.eps:
                    a = rng.integers(0, 3)
                else:
                    a = int(np.argmax(q))
                # reward: HOLD=0; LONG=+ret-cost; SHORT=-ret-cost
                if a == 1:
                    r = ret[t] - cost
                elif a == 2:
                    r = -ret[t] - cost
                else:
                    r = 0.0
                s2 = tuple(states[t + 1])
                q2 = self.qtable.setdefault(s2, [0.0, 0.0, 0.0])
                q[a] += self.lr * (r + self.gamma * max(q2) - q[a])
        self.backend = "q-table"
        log.info(f"RL train (q-table) | states={len(self.qtable)} | "
                 f"episodes={self.episodes}")
        return True

    def _train_dqn(self, data):
        try:
            X = data[self.cols].values.astype(np.float32)
            self.mu = np.nanmean(X, axis=0)
            self.sd = np.nanstd(X, axis=0) + 1e-8
            Xn = np.nan_to_num((X - self.mu) / self.sd)
            ret, cost = self._rewards(data)
            n = len(Xn)

            net = _DQN(len(self.cols), self.n_actions)
            opt = torch.optim.Adam(net.parameters(), lr=1e-3)
            loss_fn = nn.MSELoss()
            states = torch.tensor(Xn)
            rng = np.random.default_rng(7)

            for ep in range(self.episodes):
                idx = rng.permutation(n - 1)
                for i in range(0, len(idx), 128):
                    batch = idx[i:i + 128]
                    s = states[batch]
                    s2 = states[batch + 1]
                    q = net(s)
                    with torch.no_grad():
                        q_next = net(s2).max(dim=1).values
                    target = q.clone().detach()
                    for k, t in enumerate(batch):
                        # সব action-এর reward হিসাব (off-policy আপডেট)
                        r_long = ret[t] - cost
                        r_short = -ret[t] - cost
                        target[k, 0] = 0.0 + self.gamma * q_next[k]
                        target[k, 1] = r_long + self.gamma * q_next[k]
                        target[k, 2] = r_short + self.gamma * q_next[k]
                    loss = loss_fn(q, target)
                    opt.zero_grad(); loss.backward(); opt.step()
            self.dqn = net
            self.backend = "dqn-torch"
            log.info(f"RL train (DQN) | samples={n} | episodes={self.episodes}")
            return True
        except Exception as e:
            log.warning(f"DQN train ব্যর্থ ({e}) — q-table fallback।")
            return False

    # ---------- prediction ----------
    def signal(self, df_feat: pd.DataFrame) -> pd.Series:
        """প্রতিটা সারির জন্য RL signal score (-1..+1)।"""
        if self.backend is None:
            return pd.Series(0.0, index=df_feat.index)
        X = df_feat[self.cols].fillna(0).values

        if self.backend == "dqn-torch" and self.dqn is not None:
            Xn = np.nan_to_num((X.astype(np.float32) - self.mu) / self.sd)
            self.dqn.eval()
            with torch.no_grad():
                q = self.dqn(torch.tensor(Xn)).numpy()
            return self._q_to_signal(q, df_feat.index)
        else:
            states = _discretize(X, self.bins)
            q = np.array([self.qtable.get(tuple(s), [0.0, 0.0, 0.0])
                          for s in states])
            return self._q_to_signal(q, df_feat.index)

    def _q_to_signal(self, q: np.ndarray, index) -> pd.Series:
        """Q-values [hold,long,short] -> score। long-short পার্থক্য, softmax-scaled।"""
        # numerical stability
        q = q - q.max(axis=1, keepdims=True)
        e = np.exp(q)
        p = e / (e.sum(axis=1, keepdims=True) + 1e-9)
        score = p[:, 1] - p[:, 2]        # P(long) - P(short)
        return pd.Series(np.tanh(score * 3), index=index)
