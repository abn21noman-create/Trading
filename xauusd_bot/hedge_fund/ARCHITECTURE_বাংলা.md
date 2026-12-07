# 🏦 হেজ ফান্ড-স্টাইল ট্রেডিং সিস্টেম — আর্কিটেকচার ও রিসার্চ

> এই ডকুমেন্টে আছে: বড় কোয়ান্ট ফার্ম (Two Sigma, Citadel, Renaissance,
> Man Group) ২০২৬ সালে কী ব্যবহার করে, তার রিসার্চ; এবং সেই অনুযায়ী
> আমরা কী কী বানিয়েছি।

---

## 🔬 অংশ ১ — রিসার্চ (২০২৬): বড় ফার্ম কীভাবে কাজ করে

### canonical আর্কিটেকচার (Rishi Narang, "Inside the Black Box")
প্রায় সব সিস্টেমেটিক ফান্ড একই ৬টা ব্লক ব্যবহার করে:

```
        ┌─────────── DATA + RESEARCH (lifeline) ───────────┐
        │                                                   │
   ┌────────┐   ┌──────────┐   ┌──────────────┐
   │ ALPHA  │   │   RISK   │   │ TRANSACTION  │
   │ MODEL  │   │  MODEL   │   │ COST MODEL   │
   └───┬────┘   └────┬─────┘   └──────┬───────┘
       │             │                │
       └─────────────┼────────────────┘
                     ▼
          ┌────────────────────┐
          │ PORTFOLIO          │   কত কিনব/বেচব ঠিক করে
          │ CONSTRUCTION MODEL │
          └─────────┬──────────┘
                    ▼
          ┌────────────────────┐
          │  EXECUTION MODEL   │   OMS/EMS — order পাঠায়, fill ট্র্যাক করে
          │     (OMS / EMS)    │
          └────────────────────┘
```

- **Alpha Model**: ভবিষ্যৎ দাম/দিক predict করে। দুই ধরন — theory-driven
  (trend, reversion, value) আর data-driven (ML)। বড় ফার্ম দুটোই মেশায়।
- **Risk Model**: কোন exposure থেকে লস হতে পারে তা সীমিত করে (VaR, drawdown)।
- **Transaction Cost Model**: commission + slippage + spread + market impact।
- **Portfolio Construction**: তিন ইনপুট মিলিয়ে সেরা position ঠিক করে।
- **Execution**: target portfolio → বাস্তব order।

### ২০২৬-এর AI/ML আপগ্রেড (যা রিসার্চে পেলাম)
| টেকনিক | কে/কোথায় | আমাদের সিস্টেমে |
|--------|-----------|----------------|
| XGBoost/GBM directional model | Future of Algo Trading 2026 | ✅ `alpha/ml_model.py` |
| Market regime detection | arxiv 2601.19504 | ✅ `alpha/regime.py` |
| Volatility-based position sizing (ATR) | arxiv 2601.19504 | ✅ `portfolio/` |
| Drawdown-based de-risking ladder | FinAgent (arxiv 2512.02227) | ✅ `risk/manager.py` |
| Walk-forward + purged/embargo CV | backtesting best-practices 2026 | ✅ `backtest/engine.py` |
| Deflated Sharpe Ratio (overfit সংশোধন) | Bailey & López de Prado | ✅ `backtest/metrics.py` |
| Monte Carlo stress test | 65% institutional traders ব্যবহার করে | ✅ `backtest/engine.py` |
| Feature store (training=live consistency) | Quant 2.0 (Citadel, Two Sigma) | ✅ `features/engineering.py` |
| MLOps: periodic retraining (drift) | Man Group AlphaGPT | ✅ `live_trade.py` |

### সবচেয়ে গুরুত্বপূর্ণ শিক্ষা: overfitting-ই #১ শত্রু
- একটা ২০১৪ স্টাডিতে **৪৪% প্রকাশিত strategy নতুন data-তে ফেল করেছে**।
- তাই বাধ্যতামূলক validation pipeline:
  **in-sample → out-of-sample → walk-forward → paper → small live**।
- এর কোনোটাতে ফেল করলে এগোনো যাবে না।

---

## 🏗️ অংশ ২ — আমরা যা বানিয়েছি (মডিউল ম্যাপ)

```
hedge_fund/
├── settings.py            ⚙️ সব প্যারামিটার এক জায়গায় (এটাই বদলাবেন)
│
├── data/
│   └── feed.py            📡 MT5 → CSV → synthetic (auto-fallback)
│
├── features/
│   └── engineering.py     🧮 RSI, MACD, Bollinger, ATR, momentum, lags...
│
├── alpha/
│   ├── regime.py          🌡️ bull/bear/range + high/low volatility
│   ├── ml_model.py        🤖 XGBoost/GBM directional predictor
│   └── model.py           🎯 trend + reversion + ML একসাথে blend
│
├── risk/
│   └── manager.py         🛡️ drawdown stop, daily loss, de-risk ladder
│
├── costs/
│   └── transaction.py     💸 spread + slippage + commission
│
├── portfolio/
│   └── construction.py    📐 risk-based position sizing + SL/TP
│
├── execution/
│   └── broker.py          🔌 MT5 OMS/EMS (DRY_RUN=paper mode)
│
├── backtest/
│   ├── metrics.py         📊 Sharpe, Sortino, MaxDD, Deflated Sharpe
│   └── engine.py          🧪 simple + walk-forward + Monte Carlo
│
├── live_trade.py          ▶️ live/demo orchestrator (এটা run করবেন)
└── run_backtest.py        ▶️ পুরো validation চালায় (এটা আগে run করবেন)
```

---

## 🔁 অংশ ৩ — ডেটা প্রতি bar-এ যেভাবে প্রবাহিত হয়

```
নতুন candle
   ↓
[features] RSI, MACD, ATR, momentum... হিসাব
   ↓
[regime]   এখন bull/bear/range? high vol?
   ↓
[alpha]    trend-signal + reversion-signal + ML-signal → blend → score(-1..+1)
   ↓        (regime filter: প্রতিকূল হলে HOLD)
[risk]     drawdown/daily-loss ঠিক আছে? size কত কমাবো?
   ↓
[cost]     expected লাভ কি খরচ ছাড়াবে? না হলে skip
   ↓
[portfolio] কত lot? SL = entry±1.5·ATR, TP = entry±2.5·ATR
   ↓
[execution] MT5-তে order (DRY_RUN হলে শুধু লগ)
   ↓
SL/TP broker-এ বসানো → দাম পৌঁছলে অটো ক্লোজ (লাভ/লস lock)
```

---

## 📊 অংশ ৪ — কোন metric কী বলে

| Metric | ভালো মান | অর্থ |
|--------|----------|------|
| **Sharpe** | > 1 ভালো, > 2 শক্তিশালী | risk-adjusted return |
| **Sortino** | > 1 | শুধু downside risk বিবেচনা |
| **Max Drawdown** | যত ছোট তত ভালো | সর্বোচ্চ পতন |
| **Win Rate** | context-নির্ভর | কত % trade লাভে |
| **Profit Factor** | > 1.3 | মোট লাভ ÷ মোট লস |
| **Deflated Sharpe P** | > 0.5 (1-এর কাছে) | strategy সত্যি, নাকি ভাগ্য/overfit |

> ⚠️ Sharpe **৩-এর বেশি** হলে সন্দেহ করুন — সাধারণত overfitting-এর লক্ষণ।
> in-sample-এ দারুণ কিন্তু walk-forward-এ খারাপ = **classic overfit**।

---

## 🚦 অংশ ৫ — কেন এই সিস্টেম "লস করবে না" বলে না

কোনো হেজ ফান্ডই ১০০% জেতে না। Renaissance-এর Medallion fund (ইতিহাসের
সেরা) দিনের অনেক trade-এ হারে — তবু **edge × অনেক trade + কঠোর risk
control** দিয়ে overall জেতে। আমাদের সিস্টেমও সেই নীতিতে:
- ছোট লস (ATR-based SL),
- বড় লাভ (R:R ≈ 1.67),
- drawdown বাড়লে নিজে থেকে position ছোট করা,
- সীমা ছাড়ালে পুরো বন্ধ।

**তাই প্রথমে অবশ্যই Demo/paper-এ অনেকদিন চালান। `SETUP_বাংলা.md` দেখুন।**
