"""
Alpha Model (signal blender)  --  উন্নত সংস্করণ
==============================================
"Inside the Black Box" অনুযায়ী alpha = একাধিক sub-signal-এর weighted blend:
  trend + reversion + ML(tree) + Deep(LSTM/Transformer) + Extra(breakout/statarb/grid)

প্রতিটা sub-signal [-1, +1]-এ এনে blend করি, তারপর regime filter দিয়ে
ছেঁকে চূড়ান্ত signal বানাই।

আউটপুট প্রতিটা সারিতে:
  alpha_score : -1..+1 (বিশ্বাসসহ দিক)
  signal      : "BUY" / "SELL" / "HOLD"
"""
import numpy as np
import pandas as pd

from settings import CONFIG
from alpha.regime import detect as detect_regime
from alpha.ml_model import MLAlpha
from alpha.deep_model import DeepAlpha
from alpha.rl_model import RLAlpha
from alpha.ppo_model import PPOAlpha
from alpha.mtf import apply_mtf_filter
from alpha.ensemble import EnsembleMeta
from alpha.adaptive import adaptive_score
from alpha.strategies import combined_extra_signal


def _tanh(x):
    return np.tanh(x)


class AlphaModel:
    def __init__(self):
        self.ml = MLAlpha() if CONFIG.alpha.use_ml else None
        self.ml_ready = False
        self.deep = (DeepAlpha(CONFIG.alpha.deep_kind, CONFIG.alpha.deep_seq_len,
                               CONFIG.alpha.deep_epochs)
                     if CONFIG.alpha.use_deep else None)
        self.deep_ready = False
        self.rl = (RLAlpha(CONFIG.alpha.rl_mode,
                           CONFIG.alpha.rl_state_features,
                           episodes=CONFIG.alpha.rl_episodes)
                   if CONFIG.alpha.use_rl else None)
        self.rl_ready = False
        self.ppo = (PPOAlpha(CONFIG.alpha.ppo_mode,
                             CONFIG.alpha.ppo_state_features,
                             epochs=CONFIG.alpha.ppo_epochs)
                    if CONFIG.alpha.use_ppo else None)
        self.ppo_ready = False
        self.ensemble = EnsembleMeta() if CONFIG.alpha.use_ensemble else None
        self.ensemble_ready = False

    def fit(self, df_feat: pd.DataFrame):
        if self.ml is not None:
            self.ml_ready = self.ml.train(df_feat)
        if self.deep is not None:
            self.deep_ready = self.deep.train(df_feat)
        if self.rl is not None:
            self.rl_ready = self.rl.train(df_feat)
        if self.ppo is not None:
            self.ppo_ready = self.ppo.train(df_feat)
        # ensemble meta-model: একবার signal generate করে তার উপর train
        if self.ensemble is not None:
            try:
                sig_df = self._blend(df_feat)   # signals সহ (filter ছাড়া)
                self.ensemble_ready = self.ensemble.train(sig_df, df_feat["close"])
            except Exception:
                self.ensemble_ready = False

    def _blend(self, df_feat: pd.DataFrame) -> pd.DataFrame:
        """সব alpha সোর্স blend করে alpha_* কলাম ও alpha_score বানায়
        (thresholding/filter ছাড়া — ensemble train ও generate দুটোতে ব্যবহৃত)।"""
        a = CONFIG.alpha
        out = detect_regime(df_feat)

        # ---- 1) trend: MACD hist + EMA gap ----
        atr_safe = out["atr"].replace(0, np.nan).fillna(1)
        trend_sig = 0.5 * _tanh(out["macd_hist"].fillna(0) / atr_safe * 5) + \
                    0.5 * _tanh(out["ema_gap"].fillna(0) * 200)

        # ---- 2) reversion: RSI + Bollinger %B ----
        rsi_sig = _tanh((50 - out["rsi"].fillna(50)) / 20)
        bb_sig = _tanh((0.5 - out["bb_pctb"].fillna(0.5)) * 4)
        rev_sig = 0.5 * rsi_sig + 0.5 * bb_sig

        # ---- 3) ML (tree) ----
        if self.ml is not None and self.ml_ready:
            ml_sig = _tanh((self.ml.predict_proba_up(out) - 0.5) * 6)
        else:
            ml_sig = pd.Series(0.0, index=out.index)

        # ---- 4) Deep (LSTM/Transformer) ----
        if self.deep is not None and self.deep_ready:
            deep_sig = _tanh((self.deep.predict_proba_up(out) - 0.5) * 6)
        else:
            deep_sig = pd.Series(0.0, index=out.index)

        # ---- 5) Extra strategies ----
        if a.use_extra_strategies:
            extra = combined_extra_signal(out)
            extra_sig = extra["sig_extra"]
            for col in ("sig_breakout", "sig_statarb", "sig_grid"):
                out[col] = extra[col]
        else:
            extra_sig = pd.Series(0.0, index=out.index)

        # ---- 6) Reinforcement Learning (DQN/Q-table) ----
        if self.rl is not None and self.rl_ready:
            rl_sig = self.rl.signal(out)
        else:
            rl_sig = pd.Series(0.0, index=out.index)

        # ---- 7) PPO (advanced RL) ----
        if self.ppo is not None and self.ppo_ready:
            ppo_sig = self.ppo.signal(out)
        else:
            ppo_sig = pd.Series(0.0, index=out.index)

        # ---- ওজন স্বাভাবিকীকরণ (যেগুলো বন্ধ সেগুলোর ওজন বাদ) ----
        w = {"trend": a.w_trend, "reversion": a.w_reversion,
             "ml": a.w_ml if (self.ml and self.ml_ready) else 0.0,
             "deep": a.w_deep if (self.deep and self.deep_ready) else 0.0,
             "extra": a.w_extra if a.use_extra_strategies else 0.0,
             "rl": a.w_rl if (self.rl and self.rl_ready) else 0.0,
             "ppo": a.w_ppo if (self.ppo and self.ppo_ready) else 0.0}
        wsum = sum(w.values()) or 1.0

        score = (w["trend"] * trend_sig + w["reversion"] * rev_sig +
                 w["ml"] * ml_sig + w["deep"] * deep_sig +
                 w["extra"] * extra_sig + w["rl"] * rl_sig +
                 w["ppo"] * ppo_sig) / wsum

        out["alpha_trend"] = trend_sig
        out["alpha_rev"] = rev_sig
        out["alpha_ml"] = ml_sig
        out["alpha_deep"] = deep_sig
        out["alpha_extra"] = extra_sig
        out["alpha_rl"] = rl_sig
        out["alpha_ppo"] = ppo_sig
        out["alpha_score"] = score.clip(-1, 1)
        return out

    def generate(self, df_feat: pd.DataFrame) -> pd.DataFrame:
        """blend -> ensemble meta -> thresholding -> MTF filter।"""
        out = self._blend(df_feat)

        # ---- Ensemble meta-model: ৭ সোর্স combine করে score পরিমার্জন ----
        if self.ensemble is not None and self.ensemble_ready:
            meta = self.ensemble.predict(out)
            ew = CONFIG.alpha.ensemble_weight
            out["alpha_meta"] = meta
            out["alpha_score"] = ((1 - ew) * out["alpha_score"] +
                                  ew * meta).clip(-1, 1)

        # ---- Adaptive auto-weight: সাম্প্রতিক ভালো সোর্সে বেশি ঝোঁক ----
        if CONFIG.alpha.use_adaptive:
            adp = adaptive_score(out, CONFIG.alpha.adaptive_lookback)
            aw = CONFIG.alpha.adaptive_weight
            out["alpha_adaptive"] = adp
            out["alpha_score"] = ((1 - aw) * out["alpha_score"] +
                                  aw * adp).clip(-1, 1)

        # ---- regime filter + thresholding ----
        out["signal"] = "HOLD"
        base_th = CONFIG.alpha.signal_threshold
        th = np.where(out["regime_highvol"] == 1, base_th * 1.8, base_th)
        out.loc[out["alpha_score"] > th, "signal"] = "BUY"
        out.loc[out["alpha_score"] < -th, "signal"] = "SELL"

        # ---- Multi-Timeframe confirmation (higher-TF trend-এর সাথে মেলানো) ----
        out = apply_mtf_filter(out)
        return out
