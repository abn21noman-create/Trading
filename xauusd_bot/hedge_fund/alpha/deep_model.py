"""
Deep Learning Alpha (LSTM / Transformer)
========================================
সময়-ক্রমিক (sequential) প্যাটার্ন শেখে — যা সাধারণ tree-model পারে না।
২০২৬-এ হেজ ফান্ড transformer-based time-series model-এ ঝুঁকছে
(Future of Algo Trading 2026-2030)।

ডিজাইন নীতি — যেকোনো মেশিনে চলবে:
  - PyTorch থাকলে => আসল LSTM বা Transformer encoder
  - না থাকলে => sklearn MLP (sequence-flatten) fallback
  - তাও না থাকলে => logistic fallback

look-ahead bias এড়াতে label সবসময় ভবিষ্যৎ return থেকে, train শুধু অতীতে।
"""
import numpy as np
import pandas as pd

from settings import CONFIG
from features.engineering import feature_columns
from utils.logger import get_logger

log = get_logger("deep")

try:
    import torch
    import torch.nn as nn
    _HAS_TORCH = True
except Exception:
    _HAS_TORCH = False


# ----------------------------------------------------------------------
#  PyTorch মডেল সংজ্ঞা (থাকলে)
# ----------------------------------------------------------------------
if _HAS_TORCH:

    class _LSTMNet(nn.Module):
        def __init__(self, n_feat, hidden=48, layers=2, dropout=0.2):
            super().__init__()
            self.lstm = nn.LSTM(n_feat, hidden, layers, batch_first=True,
                                dropout=dropout)
            self.head = nn.Sequential(
                nn.Linear(hidden, 32), nn.ReLU(),
                nn.Dropout(dropout), nn.Linear(32, 1))

        def forward(self, x):
            out, _ = self.lstm(x)
            return self.head(out[:, -1, :]).squeeze(-1)

    class _TransformerNet(nn.Module):
        def __init__(self, n_feat, d_model=48, heads=4, layers=2, dropout=0.2):
            super().__init__()
            self.proj = nn.Linear(n_feat, d_model)
            enc = nn.TransformerEncoderLayer(
                d_model=d_model, nhead=heads, dim_feedforward=96,
                dropout=dropout, batch_first=True)
            self.encoder = nn.TransformerEncoder(enc, layers)
            self.head = nn.Sequential(
                nn.Linear(d_model, 32), nn.ReLU(),
                nn.Dropout(dropout), nn.Linear(32, 1))

        def forward(self, x):
            z = self.proj(x)
            z = self.encoder(z)
            return self.head(z[:, -1, :]).squeeze(-1)


def _make_sequences(X: np.ndarray, y: np.ndarray, seq_len: int):
    """flat feature array -> (samples, seq_len, n_feat) ক্রম বানায়।"""
    xs, ys = [], []
    for i in range(seq_len, len(X)):
        xs.append(X[i - seq_len:i])
        ys.append(y[i])
    return np.array(xs), np.array(ys)


class DeepAlpha:
    """LSTM বা Transformer ভিত্তিক directional alpha।"""

    def __init__(self, kind: str = "lstm", seq_len: int = 24, epochs: int = 12):
        self.kind = kind                 # "lstm" / "transformer"
        self.seq_len = seq_len
        self.epochs = epochs
        self.cols = feature_columns()
        self.model = None
        self.backend = None
        self.mu = None
        self.sd = None

    # ---------- training ----------
    def train(self, df_feat: pd.DataFrame) -> bool:
        a = CONFIG.alpha
        data = df_feat.copy()
        future = data["close"].shift(-a.ml_lookahead) / data["close"] - 1
        data["label"] = (future > 0).astype(int)
        data = data.iloc[:-a.ml_lookahead] if a.ml_lookahead > 0 else data
        data = data.dropna(subset=self.cols + ["label"])
        if len(data) < max(a.ml_min_train, self.seq_len + 50):
            log.warning(f"Deep model train করতে data কম ({len(data)})।")
            return False

        X = data[self.cols].values.astype(np.float32)
        y = data["label"].values.astype(np.float32)
        # normalize (train stat সংরক্ষণ করি, live-এ একই scale)
        self.mu = X.mean(axis=0)
        self.sd = X.std(axis=0) + 1e-8
        X = (X - self.mu) / self.sd

        if _HAS_TORCH:
            return self._train_torch(X, y)
        return self._train_sklearn(X, y)

    def _train_torch(self, X, y) -> bool:
        Xs, ys = _make_sequences(X, y, self.seq_len)
        if len(Xs) < 50:
            return False
        Xt = torch.tensor(Xs)
        yt = torch.tensor(ys)
        net = (_TransformerNet(X.shape[1]) if self.kind == "transformer"
               else _LSTMNet(X.shape[1]))
        opt = torch.optim.Adam(net.parameters(), lr=1e-3)
        loss_fn = nn.BCEWithLogitsLoss()
        net.train()
        bs = 64
        for ep in range(self.epochs):
            perm = torch.randperm(len(Xt))
            tot = 0.0
            for i in range(0, len(Xt), bs):
                idx = perm[i:i + bs]
                opt.zero_grad()
                out = net(Xt[idx])
                loss = loss_fn(out, yt[idx])
                loss.backward()
                opt.step()
                tot += loss.item()
        self.model = net
        self.backend = f"torch-{self.kind}"
        log.info(f"Deep model train ({self.backend}) | seq={self.seq_len} "
                 f"| samples={len(Xt)}")
        return True

    def _train_sklearn(self, X, y) -> bool:
        # sequence-flatten করে MLP — PyTorch না থাকলে fallback
        Xs, ys = _make_sequences(X, y, self.seq_len)
        if len(Xs) < 50:
            return False
        Xflat = Xs.reshape(len(Xs), -1)
        try:
            from sklearn.neural_network import MLPClassifier
            net = MLPClassifier(hidden_layer_sizes=(64, 32), max_iter=300,
                                early_stopping=True, random_state=42)
            net.fit(Xflat, ys)
            self.model = net
            self.backend = "sklearn-mlp"
        except Exception:
            from sklearn.linear_model import LogisticRegression
            net = LogisticRegression(max_iter=400)
            net.fit(Xflat, ys)
            self.model = net
            self.backend = "logistic"
        log.info(f"Deep model train ({self.backend}, fallback) | "
                 f"samples={len(Xs)}")
        return True

    # ---------- prediction ----------
    def predict_proba_up(self, df_feat: pd.DataFrame) -> pd.Series:
        if self.model is None:
            return pd.Series(0.5, index=df_feat.index)
        X = df_feat[self.cols].fillna(0).values.astype(np.float32)
        X = (X - self.mu) / self.sd
        proba = np.full(len(X), 0.5, dtype=np.float32)

        if _HAS_TORCH and self.backend and self.backend.startswith("torch"):
            self.model.eval()
            with torch.no_grad():
                for i in range(self.seq_len, len(X)):
                    seq = torch.tensor(X[i - self.seq_len:i]).unsqueeze(0)
                    logit = self.model(seq).item()
                    proba[i] = 1 / (1 + np.exp(-logit))
        else:
            for i in range(self.seq_len, len(X)):
                flat = X[i - self.seq_len:i].reshape(1, -1)
                try:
                    proba[i] = self.model.predict_proba(flat)[0, 1]
                except Exception:
                    proba[i] = float(self.model.predict(flat)[0])
        return pd.Series(proba, index=df_feat.index)
