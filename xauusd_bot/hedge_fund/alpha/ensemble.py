"""
🤝 Ensemble Meta-Model (Stacking)
=================================
৭টা alpha সোর্স (trend, reversion, ML, deep, extra, RL, PPO)-কে আরেকটা
ML মডেল দিয়ে combine করে — "stacking" (গবেষণায় প্রমাণিত শক্তিশালী)।

সাধারণ blend শুধু fixed ওজন ব্যবহার করে। meta-model শেখে কোন সোর্স কখন
বেশি নির্ভরযোগ্য, এবং সেই অনুযায়ী চূড়ান্ত signal বানায়।

Input  : প্রতিটা সোর্সের signal (alpha_trend, alpha_rev, ... alpha_ppo)
Label  : ভবিষ্যৎ return up/down
Output : meta probability -> চূড়ান্ত score (-1..+1)

Backend: LogisticRegression / GBM (scikit-learn থাকলে), নাহলে সরল গড়।
look-ahead-safe (label ভবিষ্যৎ থেকে, train শুধু অতীতে)।
"""
import numpy as np
import pandas as pd
from settings import CONFIG
from utils.logger import get_logger

log = get_logger("ensemble")

# meta-model যে সোর্স-signal গুলো input নেয়
_SRC_COLS = ["alpha_trend", "alpha_rev", "alpha_ml", "alpha_deep",
             "alpha_extra", "alpha_rl", "alpha_ppo"]


class EnsembleMeta:
    def __init__(self, lookahead: int = None):
        self.model = None
        self.kind = None
        self.cols = None
        self.lookahead = lookahead or CONFIG.alpha.ml_lookahead

    def _make(self):
        try:
            from sklearn.linear_model import LogisticRegression
            return LogisticRegression(max_iter=400, C=0.5), "logistic"
        except Exception:
            return None, "mean"

    def train(self, df_with_signals: pd.DataFrame, close: pd.Series) -> bool:
        """df_with_signals: alpha.generate()-এর আউটপুট (সব alpha_* কলাম সহ)।"""
        cols = [c for c in _SRC_COLS if c in df_with_signals.columns]
        if len(cols) < 3:
            return False
        self.cols = cols
        data = df_with_signals[cols].copy()
        future = close.shift(-self.lookahead) / close - 1
        label = (future > 0).astype(int)
        valid = data.notna().all(axis=1) & label.notna()
        # শেষ lookahead সারি বাদ
        if self.lookahead > 0:
            valid.iloc[-self.lookahead:] = False
        X = data[valid].values
        y = label[valid].values
        if len(X) < 200 or len(np.unique(y)) < 2:
            return False
        self.model, self.kind = self._make()
        if self.model is None:
            self.kind = "mean"
            return True
        try:
            self.model.fit(X, y)
            log.info(f"🤝 Ensemble meta-model train ({self.kind}) | "
                     f"sources={len(cols)} | rows={len(X)}")
            return True
        except Exception as e:
            log.warning(f"ensemble train ব্যর্থ: {e}")
            self.kind = "mean"
            return True

    def predict(self, df_with_signals: pd.DataFrame) -> pd.Series:
        """চূড়ান্ত meta-score (-1..+1)।"""
        if self.cols is None:
            return pd.Series(0.0, index=df_with_signals.index)
        X = df_with_signals[self.cols].fillna(0).values
        if self.kind == "mean" or self.model is None:
            return pd.Series(np.tanh(X.mean(axis=1) * 2),
                             index=df_with_signals.index)
        try:
            p = self.model.predict_proba(X)[:, 1]
        except Exception:
            p = (X.mean(axis=1) > 0).astype(float)
        return pd.Series(np.tanh((p - 0.5) * 4), index=df_with_signals.index)
