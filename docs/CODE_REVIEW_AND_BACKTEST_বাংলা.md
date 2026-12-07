# 🔍 কোড রিভিউ ও ব্যাকটেস্ট রিপোর্ট — `xauusd_bot/hedge_fund`

> তারিখ: ২০২৬-১১-২৯ · উৎস: Google Drive-এর `Trading.rar` · মূল কোডে কোনো পরিবর্তন করা হয়নি (শুধু password/token `.env`-এ সরানো হয়েছে)।
> **এটি আর্থিক পরামর্শ নয়।** ব্যাকটেস্ট ভালো হলেও ভবিষ্যতে লাভের কোনো নিশ্চয়তা নেই।

---

## ১. এক নজরে সারসংক্ষেপ

| প্রশ্ন | উত্তর |
|---|---|
| কোড কি চলে? | ✅ হ্যাঁ — Linux-এ (MT5 ছাড়া) CSV ডেটা দিয়ে পুরো backtest pipeline চলেছে |
| Strategy কি লাভজনক প্রমাণিত? | ❌ **না।** Out-of-sample (walk-forward) ফল **−2.05%**, Sharpe **−0.64**, Profit Factor **0.96** |
| In-sample ফল কেমন? | +56.86%, Sharpe 10.80 — কিন্তু এটা **overfitting**-এর লক্ষণ, বাস্তব নয় |
| `best_params.json`-এর দাবি (+6.0%, Sharpe 2.13) পুনরায় পাওয়া গেছে? | ❌ না — একই gold ডেটায় −2.05% এসেছে |
| Live engine কি backtest করা সেটিং ব্যবহার করে? | ❌ না — `engine.py` `best_params.json` লোড করে না; default সেটিংয়ে WF ফল **−4.67%** |
| সবচেয়ে বিপজ্জনক বাগ | 🔴 সব symbol-এ gold-এর contract size (100) ধরা — Silver-এ এক trade-এ **~২০% equity** ঝুঁকি |
| Live journal-এর +$855 লাভ কোথা থেকে? | ৭৪% ($635) এসেছে মাত্র **২টা oversized Silver trade** থেকে — ভাগ্য, দক্ষতা নয় |

**রায়:** এই কোড এখনকার অবস্থায় **আসল টাকায় চালানোর উপযুক্ত নয়।** Demo-তেও চালানোর আগে নিচের 🔴 Critical বাগগুলো ঠিক করা জরুরি।

---

## ২. ব্যাকটেস্ট ফলাফল (এই sandbox-এ চালানো)

**ডেটা:** `data/XAUUSD_history.csv` — XAUUSD M15, ৪,৪৩৪ bar (২০২৬-০৩-২৭ → ২০২৬-০৬-০৫, প্রায় ২.৫ মাস)
**সেটিং:** `best_params.json` (মূল `run_backtest.py` যেভাবে চালায়), শুরু $5,000, খরচ: spread $0.20 + slippage $0.10×2 + commission $7/lot
**পরিবেশ:** pandas 3.1, scikit-learn 1.9, xgboost 3.2। PyTorch নেই, তাই RL চলেছে Q-table-এ আর PPO numpy-তে, যা আপনার Windows-এর DQN/torch থেকে আলাদা।

### ২.১ মূল pipeline (`python run_backtest.py`)

| ধাপ | Return | Sharpe | Max DD | Win rate | Profit Factor | Trades | Deflated Sharpe |
|---|---|---|---|---|---|---|---|
| 1) Simple (in-sample) | **+56.86%** | 10.80 | −2.50% | 48.98% | 1.88 | 245 | 1.00 |
| 2) Walk-forward (13 fold, OOS) | **−2.05%** | −0.64 | −6.88% | 32.71% | 0.96 | 214 | 0.00 |
| 3) Monte Carlo (500 run) | median $4,901 · 5%: $4,273 · 95%: $5,565 · worst DD −27.36% · লাভের সম্ভাবনা **39.8%** | | | | | | |

👉 In-sample +57% বনাম out-of-sample −2% — মডেল **training ডেটা মুখস্থ করছে**, নতুন ডেটায় কাজ করছে না।

### ২.২ অতিরিক্ত যাচাই (`python diagnose_backtest.py`)

| পরীক্ষা | Return | Sharpe | Max DD (bar-level) | Max DD (রিপোর্টে) | Trades | PF |
|---|---|---|---|---|---|---|
| A) Full walk-forward | −2.05% | −0.64 | **−9.04%** | −6.88% | 214 | 0.96 |
| B) দৈনিক লস লিমিট প্রতিদিন reset করলে | −1.16% | −0.31 | −8.21% | −6.03% | 218 | 0.98 |
| C) Buy & Hold gold (একই OOS সময়) | −6.52% | — | — | — | — | — |
| D) Lean (ML/RL/PPO/ensemble বন্ধ) | −0.61% | −1.70 | −0.96% | −0.96% | 4 | 0.51 |
| E) খরচ দ্বিগুণ (news/rollover spread) | −4.32% | −1.48 | −10.21% | −8.58% | 214 | 0.92 |
| F) Default `settings.py` (live engine যা চালায়) | **−4.67%** | −1.54 | −9.36% | −6.85% | 281 | 0.93 |

**এই সংখ্যা থেকে যা বোঝা যায়:**
- **Drawdown কম দেখানো হচ্ছে:** walk-forward রিপোর্ট প্রতি fold-এর শুধু শেষ equity দেখে, তাই আসল drawdown (−9.04%) রিপোর্টে কম (−6.88%) আসে (A)।
- **খরচের প্রতি খুব সংবেদনশীল:** খরচ দ্বিগুণ হলেই লস দ্বিগুণের বেশি হয়ে যায় (E)। Profit Factor ১-এর নিচে থাকা মানে কোনো edge নেই।
- **AI অংশ পরিষ্কার উন্নতি আনে না:** AI ছাড়া (D) মাত্র ৪টা trade হয়েছে, তাই তুলনাটা দুর্বল। তবে AI চালু থাকলেও ফল লসে (A)।
- **Gold পড়ার সময়েও edge প্রমাণ হয় না:** gold এই সময়ে −6.52% পড়েছে (C), আর strategy SELL করতে পারে। তবুও সেটা লসে শেষ হয়েছে।

---

## ৩. বাস্তব Demo journal বিশ্লেষণ (`trades_journal.csv`)

> এই ফাইলটা আপনার ব্যক্তিগত ট্রেড হিস্ট্রি, তাই GitHub-এ তোলা হয়নি। শুধু সারসংক্ষেপ দেওয়া হলো।

সময়: ২০২৬-০৬-০৭ 20:20 → ২০২৬-০৬-০৯ 10:49 (**মাত্র ~৩৮ ঘণ্টা**), OPEN 287, CLOSE 299, equity $5,000 → $5,710

| Symbol | Close | মোট PnL | Win rate |
|---|---|---|---|
| XAGUSDm (Silver) | 2 | **+$635.50** | 100% |
| BTCUSDm | 148 | +$292.89 | 57% |
| USTECm | 40 | +$6.95 | 52% |
| US30m | 61 | −$18.75 | 34% |
| XAUUSDm (Gold — মূল instrument) | 48 | **−$61.11** | 29% |

- **লাভ প্রায় পুরোটাই ২টা Silver trade থেকে:** ৩৮ ঘণ্টার মোট লাভের ৭৪% এই দুটো trade থেকে এসেছে। প্রতিটায় ঝুঁকি ছিল equity-র প্রায় ২০% (বাগ 🔴১ দেখুন)। এটা ভাগ্যের ব্যাপার, দক্ষতা নয়। উল্টো দিকে গেলে দুটো trade-এই প্রায় $2,000 লস হতে পারত।
- **মূল instrument gold-এ লস:** লস হয়েছে, win rate মাত্র ২৯%।
- **অতিরিক্ত trade:** ৩৮ ঘণ্টায় ২৮৭টা trade খোলা হয়েছে। একই symbol-এ একই ১৫-মিনিটের bar-এ সর্বোচ্চ ৫টা পর্যন্ত। এর মানে position স্তূপ হচ্ছিল (বাগ 🔴৩ ও 🟠৪ দেখুন)।

---

## ৪. পাওয়া সমস্যাগুলো (গুরুত্ব অনুযায়ী)

### 🔴 Critical — Demo-তে চালানোর আগেই ঠিক করতে হবে

**🔴১. সব symbol-এ gold-এর contract size ও খরচ ধরা হয়েছে**
- **কোথায়:** `settings.py` → `CostConfig`, `portfolio/construction.py::build_order`, `costs/transaction.py`
- **কী হয়:** `contract_size = 100` (gold-এর 100 oz) সব symbol-এ ব্যবহার হয়। ফলে lot হিসাব পুরো ভুল হয়।
- **সাধারণ contract size:** নিচের সংখ্যাগুলো Exness-এর সাধারণ মান, আপনার account-এ MT5 → Symbol → Specification-এ মিলিয়ে নিন।
  - **XAGUSDm** (প্রায় 5,000 oz/lot): journal-এ 0.28 lot আর SL দূরত্ব 0.72। কোড ভাবে ঝুঁকি $20, আসলে প্রায় **$1,008 (equity-র ~২০%)**।
  - **EURUSD/GBPUSD** (100,000/lot): কোড প্রায় সবসময় সর্বোচ্চ 1.0 lot দেয়। ঝুঁকি ইচ্ছার চেয়ে কয়েক গুণ বেশি।
  - **BTC/US30/USTEC** (সাধারণত 1/lot): ঝুঁকি ইচ্ছার চেয়ে ~১০০ গুণ কম। শুধু খরচ গোনা হয়।
- **আরও যা ভুল হয়:** spread $0.20-ও সব symbol-এ ধরা হয়। তাই EURUSD-এর মতো symbol-এ খরচ আর "edge covers cost" ফিল্টার অর্থহীন হয়ে যায়।
- **সমাধান:** প্রতিটা symbol-এর `trade_contract_size`, `trade_tick_value`, `trade_tick_size` আর spread MT5-এর `symbol_info()` থেকে নিয়ে lot হিসাব করা। সঙ্গে প্রতি trade-এ টাকার অঙ্কে সর্বোচ্চ ঝুঁকির একটা হার্ড-ক্যাপ রাখা।

**🔴২. Live trading ডিফল্টে চালু, Demo যাচাই নেই**
- **কোথায়:** `settings.py` → `ExecConfig.dry_run = False`, `execution/broker.py::connect`
- **কী হয়:** কোনো চেক নেই যে account-টা আসলেই Demo। ভুল করে Real account-এ login থাকলেও বট আসল অর্ডার পাঠাবে।
- **সমাধান:** `account_info().trade_mode == ACCOUNT_TRADE_MODE_DEMO` না হলে সঙ্গে সঙ্গে বন্ধ করা। আর `dry_run = True`-কে ডিফল্ট রাখা।

**🔴৩. মোট খোলা trade-এর সীমা আর "Close All" শুধু একটা symbol-এ কাজ করে**
- **কোথায়:** `engine.py::main`, `execution/broker.py`
- **কী হয়:** Broker-এর `open_trades()`, `close_all()`, `point()`, `send_order()` সব `CONFIG.data.symbol` ব্যবহার করে। কিন্তু `engine.py` প্রতিটা pair প্রসেস করার সময় এই global মানটা বদলে দেয়।
  - `total_open` আসলে শুধু শেষ প্রসেস হওয়া symbol (USTECm)-এর trade গোনে। তাই `max_open_trades = 10` সীমা কার্যত কাজ করে না।
  - Dashboard/Telegram-এর **"Close All" বাকি symbol-এর trade বন্ধ করে না।** জরুরি অবস্থায় এটা মারাত্মক।
- **সমাধান:** প্রতিটা broker ফাংশনে symbol আলাদা প্যারামিটার হিসেবে দেওয়া। মোট trade সব symbol মিলিয়ে `positions_get()` (magic দিয়ে) থেকে গোনা।

**🔴৪. দৈনিক লস লিমিট কখনো reset হয় না**
- **কোথায়:** `risk/manager.py::start_new_day` কোথাও ডাকা হয় না
- **কী হয়:**
  - **Live-এ:** "দৈনিক ৩%" আসলে "engine চালুর পর থেকে ৩%"। একবার ছুঁলে restart না করা পর্যন্ত বট বন্ধ থাকে, আর লাভে থাকলে সীমাটা অর্থহীন।
  - **Backtest-এ:** প্রতি fold-এ এটা ৩%-এর কৃত্রিম stop হিসেবে কাজ করে। ফলে লস কিছুটা কম দেখায়।
- **সমাধান:** প্রতিদিন UTC দিন বদলালে (বা broker server time অনুযায়ী) `start_new_day(equity)` ডাকা।

**🔴৫. Telegram নিয়ন্ত্রণে নিরাপত্তা ঝুঁকি**
- **কোথায়:** `utils/notifier.py::auto_detect_chat_id`, `utils/telegram_control.py`
- **কী হয়:** `chat_id` ফাঁকা থাকলে যে প্রথম bot-কে message করে, সে-ই "মালিক" হয়ে যায়।
- **কেন বিপজ্জনক:** token আগেই প্রকাশ্যে এসেছিল। অন্য কেউ আগে "hi" পাঠালে সে `/closeall`, `/pause` চালাতে আর আপনার balance দেখতে পারবে।
- **সমাধান:**
  - token revoke করা।
  - `.env`-এ নিজের `TELEGRAM_CHAT_ID` স্থায়ীভাবে বসানো।
  - auto-detect বন্ধ রাখা।

### 🟠 High — ফলাফলকে বিভ্রান্তিকর করে

**🟠১. Optimizer overfitting আর ভুল Deflated Sharpe**
- **কোথায়:** `backtest/optimizer.py`, `tune_best.py`, `backtest/metrics.py`
- **কী হয়:** parameter বাছাই হয় walk-forward-এর ফলাফল দেখেই, তাই walk-forward আর সত্যিকারের "unseen" থাকে না।
- **DSR কেন ভুল:** Deflated Sharpe হিসাবে `n_trials` = fold সংখ্যা (১৩), যতগুলো config/parameter চেষ্টা করা হয়েছে তা নয় (৪ profile × ১৮ = ৭২টা)। তাই `best_params.json`-এ `dsr: 1.0` দেখায়, যা ভুলভাবে আশাবাদী।
- **পুনরায় যাচাই:** এখানে একই gold ডেটায় ফল এসেছে −2.05% (দাবি ছিল +6.0%)।
- **সমাধান:**
  - optimization-এর জন্য আলাদা ডেটা রাখা এবং একদম শেষে একটা কখনো-না-ছোঁয়া holdout (যেমন শেষ ২০%) দিয়ে যাচাই করা।
  - `n_trials`-এ আসল চেষ্টার সংখ্যা দেওয়া।

**🟠২. Walk-forward-এর Max Drawdown কম দেখায়**
- **কোথায়:** `backtest/engine.py::run_walk_forward`
- **কী হয়:** equity curve-এ প্রতি fold-এ শুধু একটা বিন্দু থাকে, তাই fold-এর মাঝের drawdown হারিয়ে যায়।
- **প্রভাব:** আসল −9.04%, রিপোর্টে −6.88%।
- **সমাধান:** প্রতি bar-এর equity জোড়া দেওয়া। `diagnose_backtest.py`-তে এটা করা আছে।

**🟠৩. Live engine backtest করা সেটিং ব্যবহার করে না**
- **কোথায়:** `engine.py` (যেটা `run_all.py` চালায়)
- **কী হয়:** `apply_best_params()` ডাকা হয় না, তাই live চলে `signal_threshold = 0.0` দিয়ে। এতে প্রায় প্রতিটা bar-এ trade হয়।
- **প্রভাব:** এই default সেটিংয়ে WF ফল −4.67%।
- **সমাধান:** সব entry point-এ একই config লোড করা আর চালু হওয়ার সময় লগে config-এর hash ছাপানো।

**🟠৪. চলমান (অসম্পূর্ণ) bar-এ signal**
- **কোথায়:** `data/feed.py::get_bars_for_symbol`, `engine.py::step`
- **কী হয়:** `copy_rates_from_pos(..., 0, n)` বর্তমানে চলমান bar-টাও আনে। নতুন bar শুরু হওয়ার মুহূর্তে শেষ সারিটা প্রায় খালি bar, আর trade হয় সেটার উপর।
- **প্রভাব:** backtest হয় সম্পূর্ণ bar-এর close-এ। তাই live আর backtest আলাদা জিনিস মাপে।
- **সমাধান:** সিদ্ধান্ত নেওয়া শুধু সর্বশেষ **সম্পূর্ণ** bar (`iloc[-2]`) দেখে।

**🟠৫. Ensemble meta-model in-sample prediction-এ train হয়**
- **কোথায়:** `alpha/model.py::fit`, `alpha/ensemble.py`
- **কী হয়:** ML/RL/PPO যে ডেটায় train হয়েছে, সেই ডেটাতেই তাদের নিজেদের prediction দিয়ে meta-model train হয়। মডেল নিজের training ডেটায় অতিরিক্ত আত্মবিশ্বাসী থাকে, তাই meta-model তাদের অন্ধভাবে বিশ্বাস করতে শেখে।
- **প্রভাব:** in-sample-এ দারুণ, OOS-এ ব্যর্থ।
- **সমাধান:** out-of-fold (time-series CV) prediction-এ meta-model train করা।

**🟠৬. একাধিক entry point একসাথে চলতে পারে**
- **কোথায়:** `live_trade.py`, `multi_trade.py`, `engine.py`, `run_all.py`, `start.py`, `watchdog.py`
- **কী হয়:** সবগুলো একই `magic` নম্বরে অর্ডার পাঠায়, আর একটার বেশি চালু থাকলে duplicate trade হবে। journal-এ একই bar-এ ৫টা পর্যন্ত entry এর একটা সম্ভাব্য কারণ।
- **সমাধান:** একটাই entry point রাখা, আর lock-file দিয়ে দ্বিতীয় instance চালু হওয়া আটকানো।

### 🟡 Medium

- **RL Q-table-এর ভুল state ভাগ:** `alpha/rl_model.py::_discretize`-এ quantile bin প্রতিবার নতুন ডেটা থেকে হিসাব হয়। তাই training আর prediction-এর state মেলে না, আর test window-এর ভবিষ্যৎ ডেটার distribution-ও ঢুকে যায় (হালকা look-ahead)। সমাধান: training-এর bin edge সংরক্ষণ করে পুনরায় ব্যবহার করা।
- **RL-এর খরচ সব symbol-এ gold-এর মতো:** RL reward-এর খরচ `(spread+slippage)/mean_price`, যেখানে gold-এর $ মান সব symbol-এ বসানো। EURUSD-এ প্রতি trade-এ খরচ প্রায় ২৬% দাঁড়ায়, তাই RL সেখানে কার্যত সবসময় HOLD শেখে।
- **সব সুরক্ষা ফিল্টার বন্ধ:**
  - Session, spread ও news ফিল্টার বন্ধ (`use_*_filter = False`)। `max_spread_price = 1000` থাকায় spread ফিল্টার কার্যত কোনো কাজই করে না।
  - `two_loss_rule = False`, `max_trades_per_day = 0` (সীমাহীন)।
  - `MTF` বন্ধ।
- **একক উৎসের সত্য নেই:** `CONFIG.data.symbol` global mutable state, যা multi-pair-এ race/ভুলের উৎস।
- **ডেটা খুব কম:** মাত্র ~২.৫ মাস M15 ডেটা। ১০টা মডেল আর ৩০+ parameter নির্ভরযোগ্যভাবে যাচাইয়ের জন্য এটা যথেষ্ট নয়। কমপক্ষে কয়েক বছরের ডেটা দরকার (MT5 থেকে export করা যায়)।
- **Margin ও লিভারেজ উপেক্ষিত:** একসাথে ১০টা trade খোলা থাকলে margin যথেষ্ট কিনা, তা কোথাও যাচাই হয় না।

### ✅ যা ভালো আছে

- **পরিষ্কার স্তরভিত্তিক গঠন:** features → alpha → risk → portfolio → execution।
- **Walk-forward ও Monte Carlo আছে:** embargo gap সহ walk-forward (embargo 10 > label lookahead 4, এটা ঠিক আছে) আর Monte Carlo যাচাই।
- **খরচ ধরা হয়েছে:** spread + slippage + commission backtest-এ গোনা হয়।
- **একই bar-এ SL ও TP দুটো ছুঁলে SL ধরা হয়:** এটা রক্ষণশীল, ভালো।
- **Adaptive weight-এ look-ahead নেই:** hit-rate `shift(1)` করা আছে, ঠিক আছে।
- **SL/TP broker server-এ বসে:** সঙ্গে break-even, trailing আর partial TP আছে।
- **Drawdown বাড়লে size কমে:** de-risking ladder আছে।
- **বাংলায় ভালো ডকুমেন্টেশন ও কমেন্ট।**

---

## ৫. সুপারিশকৃত পরবর্তী ধাপ (ক্রম অনুযায়ী)

1. **নিরাপত্তা:** MT5 password বদলান, Telegram token revoke করুন, `.env`-এ নিজের `TELEGRAM_CHAT_ID` বসান।
2. **🔴 বাগ ঠিক করা:** per-symbol contract size/tick value, Demo-only লক, `dry_run=True` ডিফল্ট, সব-symbol মিলিয়ে open trade গণনা ও Close All, দৈনিক reset, Telegram auto-detect বন্ধ।
3. **সৎ যাচাই:** bar-level drawdown, আসল `n_trials`, কখনো-না-ছোঁয়া holdout, চলমান bar বাদ দেওয়া, out-of-fold ensemble।
4. **বেশি ডেটা:** MT5 থেকে অন্তত ২–৩ বছরের M15 ডেটা export করে আবার backtest করা।
5. **সরল থেকে শুরু:** আগে প্রমাণ করুন যে সরল একটা strategy (যেমন trend + ATR) খরচের পরেও out-of-sample-এ লাভ করে। তারপর ML/RL যোগ করুন, আর প্রতিটা অংশ আলাদাভাবে প্রমাণ করুন যে সেটা ফল উন্নত করে।
6. **লম্বা Demo পরীক্ষা:** কমপক্ষে ১–৩ মাস Demo-তে স্থির ছোট ঝুঁকিতে চালিয়ে দেখা।

---

## ৬. নিজে আবার চালাতে চাইলে

```bash
cd xauusd_bot/hedge_fund
pip install pandas numpy scikit-learn xgboost
python run_backtest.py            # মূল pipeline (report.html বানায়)
python diagnose_backtest.py       # এই রিপোর্টের A–E পরীক্ষা (diagnose_results.json)
```
