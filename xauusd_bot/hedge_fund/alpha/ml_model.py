"""
ML Alpha Model
==============
gradient-boosting / random-forest দিয়ে পরবর্তী কয়েক bar-এর দিক (up/down)
predict করে। হেজ ফান্ড 2026-এ XGBoost/GBM + walk-forward এই combo খুব
ব্যবহার করে (Future of Algo Trading 2026-2030)।

- XGBoost থাকলে সেটা, নাহলে scikit-learn GradientBoosting, নাহলে logistic—
  fallback chain রাখা হয়েছে যাতে যেকোনো মেশিনে চলে।
- look-ahead bias এড়াতে label সবসময় ভবিষ্যৎ return থেকে বানানো, এবং
  শুধু অতীত data-তে train করা হয়।
"""
import numpy as np
import pandas as pd

from settings import CONFIG
from features.engineering import feature_columns
from utils.logger import get_logger

log = get_logger("ml")


def _make_model():
    """সবচেয়ে ভালো যেটা পাওয়া যায় সেটা বেছে নেয়।"""
    try:
        from xgboost import XGBClassifier
        return XGBClassifier(
            n_estimators=200, max_depth=4, learning_rate=0.05,
            subsample=0.8, colsample_bytree=0.8, eval_metric="logloss",
            n_jobs=2, random_state=42,
        ), "xgboost"
    except Exception:
        pass
    try:
        from sklearn.ensemble import GradientBoostingClassifier
        return GradientBoostingClassifier(
            n_estimators=150, max_depth=3, learning_rate=0.05,
            subsample=0.8, random_state=42,
        ), "sklearn-gbm"
    except Exception:
        pass
    from sklearn.linear_model import LogisticRegression
    return LogisticRegression(max_iter=500), "logistic"


def make_labels(df: pd.DataFrame, lookahead: int) -> pd.Series:
    """ভবিষ্যৎ return > 0 হলে 1 (up), নাহলে 0 (down)। look-ahead-safe।"""
    future_ret = df["close"].shift(-lookahead) / df["close"] - 1
    return (future_ret > 0).astype(int)


class MLAlpha:
    def __init__(self):
        self.model = None
        self.kind = None
        self.cols = feature_columns()

    def train(self, df_feat: pd.DataFrame) -> bool:
        a = CONFIG.alpha
        data = df_feat.copy()
        data["label"] = make_labels(data, a.ml_lookahead)
        # শেষ lookahead সারিতে label নেই, বাদ দিই
        data = data.iloc[:-a.ml_lookahead] if a.ml_lookahead > 0 else data
        data = data.dropna(subset=self.cols + ["label"])
        if len(data) < a.ml_min_train:
            log.warning(f"ML train করতে যথেষ্ট data নেই ({len(data)})।")
            return False

        X, y = data[self.cols].values, data["label"].values
        self.model, self.kind = _make_model()
        self.model.fit(X, y)
        log.info(f"ML model train হলো ({self.kind}) | rows={len(data)}")
        return True

    def predict_proba_up(self, df_feat: pd.DataFrame) -> pd.Series:
        """প্রতিটা সারির জন্য 'up' হওয়ার probability (0..1)।"""
        if self.model is None:
            return pd.Series(0.5, index=df_feat.index)
        X = df_feat[self.cols].fillna(0).values
        try:
            proba = self.model.predict_proba(X)[:, 1]
        except Exception:
            proba = self.model.predict(X).astype(float)
        return pd.Series(proba, index=df_feat.index)
