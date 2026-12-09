# 🔬 গবেষণা + সম্পূর্ণ সংশোধন রিপোর্ট (Bot v2)

> **এক লাইনে:** পুরোনো bot-এর সব 🔴 নিরাপত্তা bug ঠিক করা হয়েছে। জটিল ML/RL strategy বাদ দিয়ে একটা সহজ, গবেষণা-ভিত্তিক trend strategy আনা হয়েছে, আর পুরো backtest এখন সৎভাবে মাপা হয়। **কিন্তু সৎ যাচাইয়ে কোনো symbol-এই নির্ভরযোগ্য লাভের প্রমাণ পাওয়া যায়নি।** তাই bot শুধু **DEMO**-তে চলবে (কোড দিয়ে আটকানো), আর ডিফল্ট mode হলো **DRY_RUN**।

---

## ০. সংক্ষেপে কী বদলেছে

| বিষয় | আগে | এখন |
|---|---|---|
| Entry point | `engine.py`, `live_trade.py`, `multi_trade.py`, `start.py`… একই magic number দিয়ে একসাথে চলতে পারত | **শুধু `python bot.py`**। lock file থাকায় দুটো একসাথে চলে না। পুরোনোগুলো বন্ধ (`legacy_guard.py`) |
| Account | real/demo যাচাই ছিল না, `dry_run=False` | **শুধু DEMO** (`account_info().trade_mode`)। ডিফল্ট `DRY_RUN=1` |
| Lot হিসাব | সব symbol-এ gold-এর `contract_size=100`। silver-এ প্রতি trade-এ equity-র ~২০% ঝুঁকি | per-symbol spec (`instruments.py`), MT5-এ `order_calc_profit`। lot নিচের দিকে round হয়। min lot-এ ঝুঁকি বেশি হলে **trade বাদ**। ডলারে hard cap আছে |
| Multi-symbol | open trade গোনা ও Close-All শুধু শেষ symbol-এ হতো | সব symbol মিলিয়ে গোনা হয় (magic দিয়ে)। Close-All **সব symbol** বন্ধ করে |
| Daily loss | `start_new_day` কখনো ডাকা হতো না, তাই limit কাজ করত না | UTC দিন বদলালে নিজে থেকেই reset হয় (bot + RiskManager দুটোতেই) |
| Signal | forming (অসম্পূর্ণ) bar থেকে নেওয়া হতো | শুধু **বন্ধ bar** (`copy_rates_from_pos(...,1,n)`)। backtest আর live-এ হুবহু একই কোড |
| Telegram | chat_id auto-detect হতো, ফলে **যে প্রথমে message দিত সে-ই মালিক** হয়ে যেত | শুধু `.env`-এর `TELEGRAM_CHAT_ID` মানা হয়। না থাকলে listener বন্ধ থাকে |
| Order | `order_check` ছিল না, None check ছিল না | `order_check` চলে, filling mode (FOK/IOC/RETURN) fallback আছে, stops-level/volume যাচাই হয় |
| Filter | সব filter বন্ধ ছিল, `max_spread=1000`, দিনে trade সীমাহীন | spread/news filter **fail-closed**। দিনে ৩টা trade, পরপর ২ লস হলে বন্ধ, এক symbol-এ ১টা position |
| Backtest | DD মাপা হতো fold-শেষে। DSR-এ trial সংখ্যা ধরা হতো fold সংখ্যা (আসলে চেষ্টা হয়েছিল ৭২টা config)। gold-এর খরচ সব symbol-এ বসানো ছিল | প্রতি bar-এ DD মাপা হয়, পরের bar-এ fill হয়, SL আগে ধরা হয়। আসল N দিয়ে DSR, সাথে **PBO (CSCV)**। ছোঁয়া হয়নি এমন **holdout** রাখা হয়েছে। দ্বিগুণ খরচেও test হয় |
| Strategy | ৭টা সোর্স (ML/Deep/RL/PPO/Ensemble), `signal_threshold=0.0` | সহজ trend: Donchian breakout + EMA filter + ATR trailing stop (মাত্র ২–৩টা parameter) |

---

## ১. গবেষণা: কী পেলাম (সূত্রসহ)

### ১.১ MT5-এ সঠিক lot sizing
- **সূত্র:** `lot = ঝুঁকির টাকা ÷ (১ lot-এ SL hit হলে ক্ষতি)`। ক্ষতির হিসাব নির্ভরযোগ্যভাবে পাওয়া যায় `order_calc_profit(type, symbol, 1.0, entry, sl)` থেকে। আরেক উপায়: SL দূরত্ব ÷ `trade_tick_size` × `trade_tick_value`। `point` নয়, **tick size** ব্যবহার করতে হয়।
- lot-কে `volume_step`-এ **নিচের দিকে** round করতে হয়। `volume_min`-এর কম হলে trade বাদ দিতে হয়। `trade_stops_level`-এর চেয়ে কাছে SL দেওয়া যায় না।
- সূত্র: MQL5 community blog (post 774187, 782270, 779557) ও MQL5 Book-এর "OrderCalcProfit" অধ্যায়।

### ১.২ Exness contract spec ও খরচ
- Contract size: Forex = 100,000। **XAU = 100 oz**, **XAG = 5,000 oz**। BTC/ETH = 1 coin, index = 1 contract। (সূত্র: Exness Help Center "Common trading terms", "Cryptocurrencies", "Account type suffixes"। Standard account-এর suffix হলো `m`।)
- XAUUSD Standard-এ গড় spread ≈ 24 point = **$0.24/oz**, অর্থাৎ ১ lot-এ round-trip প্রায় $24। কোনো commission নেই। পুরোনো কোডে spread ধরা ছিল $0.20 আর commission $7, যা Standard account-এর সাথে মেলে না। এখন spread $0.25 আর commission 0।
- **Silver-এর ঘটনা ব্যাখ্যা:** 5,000 oz contract-এ gold-এর 100 বসানোয় lot ৫০ গুণ বড় হতো। journal-এ দেখা যায় XAG-এ 0.28 lot, প্রতি trade-এ ঝুঁকি ≈ **$1,008 (equity-র ২০%)**। সেই দুটো trade-এর +$635 লাভ **ভাগ্য ছিল, দক্ষতা নয়**।

### ১.৩ Overfitting (সবচেয়ে গুরুত্বপূর্ণ)
- **Deflated Sharpe Ratio** (Bailey & López de Prado, 2014): N-এর জায়গায় **মোট যতগুলো config চেষ্টা হয়েছে** সেই সংখ্যা বসাতে হয়। কোনো edge না থাকলেও সেরা Sharpe-এর প্রত্যাশিত মান ≈ σ·√(2 ln N)। পুরোনো optimizer ৭২টা config চেষ্টা করেছিল, অথচ DSR-এ N ধরা হয়েছিল ১৩ (fold সংখ্যা)।
- **PBO / CSCV** (Bailey et al., 2015): ~০.৫-এর বেশি হলে বুঝতে হবে "সেরা config বাছাই" আসলে noise।
- একই holdout বারবার দেখলে সেটা আর holdout থাকে না। এখানে holdout প্রতি symbol-এ **একবারই** দেখা হয়েছে।

### ১.৪ কোন strategy-র পক্ষে প্রমাণ আছে?
- **Time-series momentum / trend following:**
  - Moskowitz, Ooi ও Pedersen (2012) 58টা futures-এ, 1–12 মাস horizon-এ এই প্রভাব পেয়েছেন।
  - Hurst, Ooi ও Pedersen (2017) 1880–2016 সময়ের 67টা market দেখেছেন ([PDF](https://fairmodel.econ.yale.edu/ec439/hurst.pdf))। পুরো portfolio-র Sharpe ~0.76, কিন্তু **একক market-এ মাত্র ~0.4**।
- **Intraday momentum** (Baltussen ও অন্যান্য; Gao 2018): futures-এ আছে। তবে GLD-এ intraday predictability খুব দুর্বল (R² ≈ 0.5%)।
- **Donchian breakout** ([StatOasis, 900 backtest](https://statoasis.com/overfit/research/donchian-channel)): খরচ ধরার পরেও অনেক variant লাভজনক ছিল। কিন্তু **একক market-এ ফল খুব মিশ্র**।
- **Volatility targeting** (Harvey et al., 2018): commodity-তে Sharpe প্রায় বাড়ে না, তবে বড় লস (tail risk) কমায়। তাই আমরা ATR দিয়ে position size করি, যাতে প্রতি trade-এ ঝুঁকি স্থির থাকে।
- **Gold-এর সময়:** London–NY overlap (≈13–17 UTC)-এ liquidity সবচেয়ে বেশি আর spread সবচেয়ে কম। এশিয়া session-এ spread চওড়া ([TMGM](https://www.tmgm.com/en/academy/trading-academy/gold-trading-hours), [Tradin](https://tradin.com/blog/gold-trading-hours))। তাই নতুন entry শুধু 07–20 UTC-এ হয় (index-এ 13–20)।
- **বাস্তবতা:** ESMA/FCA-র তথ্য অনুযায়ী retail CFD account-এর **৭৪–৮৯% টাকা হারায়**।

**সিদ্ধান্ত:** একক market-এ ১৫ মিনিটের trend-এর edge ছোট, আর খরচ সেটা খেয়ে ফেলতে পারে। তাই লক্ষ্য রাখা হয়েছে "জেতার যন্ত্র" নয়, বরং **কম parameter, কম trade, সীমিত ঝুঁকি, আর সৎ মাপ**।

---

## ২. নতুন Strategy (v2) — `strategy/trend.py`

- **donchian** (ডিফল্ট):
  - শেষ বন্ধ bar-এর close আগের ২৪ ঘণ্টার high ভাঙলে **BUY**, তবে শর্ত হলো দাম ৪ দিনের EMA-র ওপরে থাকতে হবে। low ভাঙলে আর EMA-র নিচে থাকলে **SELL**।
  - Exit হয় দুইভাবে: (ক) উল্টো দিকের ১২ ঘণ্টার channel ভাঙলে, অথবা (খ) **৩×ATR trailing stop** ছুঁলে। trailing stop শুধু লাভের দিকে টাইট হয়, কখনো ঢিলা হয় না।
- **ema** (বিকল্প): fast/slow EMA crossover, একই trailing stop দিয়ে।
- Parameter ঘণ্টায় দেওয়া। ⚠️ **সংশোধন (Round 3):** lookback-এর অর্থ timeframe-নিরপেক্ষ, কিন্তু ATR-এর নয়। M15 bar-এর range H1-এর প্রায় অর্ধেক, তাই M15-এ "3×ATR" stop আসলে প্রায় অর্ধেক চওড়া হয়। এখন ডিফল্ট timeframe **H1**।
- Grid আগে থেকেই ঠিক করা, প্রথমে **১২টা trial**। Round 3-এ ধীর donchian (96h, 192h) যোগ করে **১৬টা**। report-এ সবগুলো গোনা হয়।
- প্রথম DEFAULT (donchian, 24h, 3×ATR) ডেটা দেখার আগেই বাছা হয়েছিল। **Round 3-এ বদলে donchian 192h, 3×ATR, H1** করা হয়েছে। এটা ১০ বছরের gold data-য় শেখার অংশে বাছা, তারপর দুটো না-দেখা সময়ে যাচাই করা (`docs/RESEARCH_LOG_বাংলা.md`)।
- TP নেই, break-even নেই, partial close নেই। backtest-এ যা মাপা হয়েছে, live-এও ঠিক তাই চলে।

---

## ৩. সৎ Backtest ফলাফল (`run_v2_research.py`)

**পদ্ধতি:**
- প্রতি symbol-এর শেষ ২৫% = **HOLDOUT**। কোনো বাছাইয়ে এটা ব্যবহার হয়নি।
- প্রথম ৭৫%-এ rolling walk-forward চালানো হয়েছে (train 40%, test 15%, embargo 10 bar)।
- খরচ per-symbol। fill পরের bar-এর open-এ। SL আগে ধরা হয়। gap হলে fill হয় open দামে।
- দিনে ৩টা trade, daily loss 2%, max DD 10% — সবই প্রয়োগ করা হয়েছে।

### ৩.১ আপনার account-এর মতো: $5,000, প্রতি trade-এ 0.5% ঝুঁকি

| Symbol | Walk-forward (OOS) | DEFAULT holdout | holdout 2× খরচ | grid-এ লাভজনক | PBO |
|---|---|---|---|---|---|
| XAUUSD | −1.84% (n=14, PF 0.56) | −0.26% (n=1)* | −0.27% | 6/12 | 0.50 |
| XAGUSD | −0.50% (n=3) | 0 trade* | 0 | 0/12 | — |
| EURUSD | −0.43% (n=16, PF 0.85) | −1.42% (n=13, PF 0.67) | −2.24% | 7/12 | 0.47 |
| GBPUSD | −3.05% (n=28, PF 0.55) | −1.00% (n=15, PF 0.75) | −1.91% | 6/12 | 0.70 |
| USDJPY | +1.93% (n=9, PF 1.90) | −3.29% (n=11, PF 0.11) | −3.95% | 4/12 | 0.37 |
| AUDUSD | −5.29% (n=25, PF 0.33) | +1.92% (n=12, PF 1.98) | +1.07% | 9/12 | 0.29 |
| BTCUSD | +3.84% (n=11, PF 2.50) | +0.78% (n=18, PF 1.20) | +0.38% | 8/12 | 0.49 |
| ETHUSD | −1.29% (n=17, PF 0.62) | −1.02% (n=15, PF 0.68) | −1.75% | 1/12 | 0.74 |
| US30 | −0.59% (n=7) | −1.62% (n=8, PF 0.26) | −1.68% | 6/12 | 0.67 |
| USTEC | −0.37% (n=11) | +2.41% (n=5, PF 5.32) | +2.38% | 9/12 | 0.40 |

\* **গুরুত্বপূর্ণ:** $5,000 account-এ 0.5% ঝুঁকি মানে প্রতি trade-এ $25। এই সময়ে gold-এর (≈$4,400) 3×ATR stop দিলে **0.01 lot-এও ঝুঁকি $25-এর বেশি** দাঁড়ায়। তাই সঠিক sizing অনুযায়ী XAU-এর ৪৯টা signal-এর ৪৮টাই বাদ পড়েছে। silver-এর সব signal বাদ পড়েছে (0.01 lot = 50 oz)।

এর মানে, পুরোনো bot যে ঝুঁকিতে gold/silver trade করত, **$5,000-এ সেটা নিরাপদে সম্ভবই নয়**। ঝুঁকি বাড়িয়ে 1% করলে XAU-তে ২০টা trade হয়, কিন্তু ফল −3.35% (PF 0.60)।

### ৩.২ শুধু signal-এর গুণমান মাপতে: $100,000 (lot-এর সীমা বাধা দেয় না)

| Data | সময় | Walk-forward | DEFAULT holdout | 2× খরচ | PBO |
|---|---|---|---|---|---|
| XAUUSD (repo) | 2026-03→06 | −3.95% (PF 0.17) | −0.69% (PF 0.70) | −0.75% | 0.79 |
| XAUUSD H1 (বাইরের)† | 2024-04→10 | +1.78% (PF 1.36) | +0.29% (PF 1.10) | +0.15% | 0.86 |
| XAUUSD H1 (বাইরের)† | 2025-01→10 | −0.53% (PF 0.91) | +3.61% (PF 1.85) | +3.46% | 0.43 |
| XAUUSD M15 (বাইরের)† | 2026-09→11 | −1.30% (PF 0.71) | +1.54% (PF 1.65) | +1.47% | 0.20 |
| XAUUSD H1 (বাইরের)† | 2023-01→03 | +0.08% | −0.01% | −0.05% | 0.23 |
| ১০টা repo symbol-এর holdout যোগফল | 2026-05→06 | | **−5.68%** | | |

† বাইরের data হলো GitHub-এর পাবলিক CSV (budimanlai/forex-tick, SandileJ/Analysing_GOLD, agataofrancisco/Vibe-Trading-v2, ellipti/BOT)। শুধু স্বাধীন যাচাইয়ের জন্য ব্যবহার করা হয়েছে, repo-তে রাখা হয়নি, আর এর মান যাচাই করা সম্ভব হয়নি।

### ৩.৩ তুলনা: পুরোনো bot (একই XAU data, walk-forward)
- পুরোনো (best_params): **−2.05%**, PF 0.96, ২১৪টা trade। নতুন কঠোর settings-এ পুরোনো engine: −2.53%, PF 0.92, ২১৮টা trade।
- পুরোনো (default settings, যা আসলে live চলত): **−4.67%**, ২৮১টা trade।
- v2 সংখ্যায় খুব একটা ভালো **নয়**। তবে trade ~১০ গুণ কম, প্রতি trade-এর ঝুঁকি সীমিত, আর খরচ কম।

### ৩.৪ সৎ উপসংহার
1. **কোনো symbol-এই পরিসংখ্যানগতভাবে নির্ভরযোগ্য edge নেই।** DSR সব জায়গায় ≤ 0.53, আর অনেক জায়গায় PBO ≥ 0.5।
2. **Walk-forward-এ "সেরা config বাছাই" সাহায্য করেনি।** তাই live-এ আগে থেকে ঠিক করা DEFAULT config চলে। optimizer চালিয়ে নতুন "সেরা" খোঁজা **উচিত নয়**।
3. Data মাত্র ~২.৫ মাসের (repo)। এত কম data-তে কোনো strategy প্রমাণ বা বাতিল করা যায় না।
4. Gold-এ বাইরের ৪টা সময়কালের ৩টায় DEFAULT holdout সামান্য লাভে ছিল, আর repo-র সময়কালে লসে। এটা "হয়তো সামান্য কিছু আছে" বলার মতো, **"লাভ হবে" বলার মতো নয়**।

---

## ৪. পরের ধাপ (সুপারিশ)

1. `.env`-এ `DRY_RUN=1` রেখে কয়েক দিন `python bot.py` চালান। লগ ও Telegram ঠিকঠাক কাজ করছে কিনা দেখুন।
2. তারপর **demo-তে** `DRY_RUN=0` দিয়ে **কমপক্ষে ৩ মাস** forward test করুন। নিয়মে **কোনো পরিবর্তন করবেন না**।
3. **আগে থেকেই পাস-শর্ত ঠিক করে রাখুন:** ≥ ৫০টা trade, খরচ বাদে PF > 1.1, max DD < 10%। শর্ত পূরণ না হলে real টাকা নয়।
4. Real account-এ চালু করতে কোডেই `require_demo` বদলাতে হবে। এটা ইচ্ছাকৃতভাবে কঠিন রাখা হয়েছে।
5. ⚠️ **এখনই করুন:** আগের MT5 password বদলান এবং পুরোনো Telegram token revoke করুন (@BotFather → /revoke)। এগুলো আগে কোডে ছিল।

---

## ৫. কীভাবে চালাবেন

```bash
cd xauusd_bot/hedge_fund
copy .env.example .env          # Windows (Linux/mac: cp)
pip install -r requirements.txt
python -m unittest discover -s tests -v   # ২৬টা test (MT5 ছাড়াই চলে)
python run_v2_research.py                 # সৎ backtest (এই রিপোর্টের সংখ্যা)
python bot.py --once                      # একবার যাচাই
python start.py                           # doctor + watchdog + bot
```

নতুন/বদলানো ফাইল: `bot.py`, `instruments.py`, `risk/sizing.py`, `strategy/trend.py`, `backtest/v2.py`, `run_v2_research.py`, `tests/test_v2.py`, `legacy_guard.py`, `execution/broker.py`, `settings.py` (`BotConfig`), `utils/notifier.py`, `utils/telegram_control.py`, `start.py`, `watchdog.py`, `run_all.py`।

**সীমাবদ্ধতা:**
- আসল MT5 terminal-এ এই কোড পরীক্ষা করা যায়নি (sandbox-এ Windows/MT5 নেই)। broker ও bot-এর live path `FakeMT5` দিয়ে test করা হয়েছে। প্রথমবার demo-তে লগ খেয়াল করে দেখুন।
- spread-এর মানগুলো আনুমানিক। live-এ আসল tick spread দেখে filter হয়।
- পুরোনো ML/RL কোড রেখে দেওয়া হয়েছে, তবে বন্ধ (শুধু `LEGACY_ENGINE=1` দিলে চলে, তাও জোর করে DRY_RUN-এ)।

---

## ৬. 👻 Shadow Learning — "বেশি বেশি trade করে নিজে শেখা" (নিরাপদ রূপ)

**ধারণা:** bot প্রতিটা নতুন বন্ধ candle-এ **১০টা symbol × ১৬টা strategy variant = ১৬০টা "ছায়া" account** একসাথে চালায় (Round 3-এর আগে ১২টা variant ছিল)। এগুলো **virtual**, কোনো order যায় না।
- ফলে দিনে অনেক trade-এর data জমে, অথচ account-এর ঝুঁকি শূন্য।
- ফল মাপা হয় R-এ (1R = entry-র সময় SL পর্যন্ত দূরত্ব)। তাই $5,000-এর min-lot সমস্যা শেখায় বাধা দেয় না।
- প্রতিটা trade থেকে spread ও slippage-এর খরচ বাদ দেওয়া হয়।

**প্রতিদিন একবার bot নিজে থেকে `learning/learn.py` চালায়।** কোনো জোড়া promote হয় শুধু তখনই, যখন **সবগুলো** শর্ত পূরণ হয়:

| শর্ত | কেন |
|---|---|
| ≥ ৫০টা forward trade এবং ≥ ৩০ দিন | অল্প data মানেই noise |
| খরচ বাদে গড় R > 0, PF ≥ 1.1 | খরচ বাদ দিলে লাভ না থাকলে কোনো মূল্য নেই |
| Holm সংশোধিত t-stat (১৭৬টা পরীক্ষার family: ১৬০ জোড়া + ১৬ variant; সবচেয়ে কঠোর ধাপে ≈ ৩.৫) | ১৬০টা একসাথে পরীক্ষা করলে কয়েকটা ভাগ্যক্রমেই ভালো দেখাবে |
| প্রথম ও শেষ অর্ধেক দুটোতেই লাভ | স্থায়িত্ব যাচাই |

- পাস করলে সেই symbol ও variant `strategy_config.json`-এ লেখা হয়। bot তখন সেখানে **demo order** দেয়, আর Telegram-এ জানায়।
- পরে খারাপ হলে (শেষ ৫০টা trade-এ গড় R < 0) bot নিজে থেকেই সেটা **বাদ দেয়**।

**আপগ্রেড (research round 2): "pooled" স্তর।** একটা জোড়ায় প্রমাণ জমতে কয়েক বছর লাগে (power analysis দেখুন `docs/RESEARCH_LOG_বাংলা.md`)। তাই এখন একটা variant-এর **সব symbol-এর trade একসাথে** পরীক্ষা হয় (১০ গুণ বেশি data)। শর্ত: উপরের সবগুলো, সঙ্গে ≥ ১৫০টা trade, ≥ ৬০% symbol-এ লাভ, এবং সেরা ২টা symbol বাদ দিলেও লাভ। পাস করলে সেই variant হয় bot-এর নতুন **default** strategy। পরে শেষ ১০০টা trade-এ গড় < 0 হলে নিজে থেকে বাদ যায়।

**ঐতিহাসিক data-য় pipeline test** (`python learning/learn.py --backfill`, প্রায় ২.৫ মাস):
- মোট **5,137টা shadow trade** হয়েছে।
- ১২০টা জোড়ার মধ্যে মাত্র **৩৯টা** লাভে ছিল (Round 3-এর আগের ১২টা variant, M15)।
- খরচের আগে গড় +0.038R, খরচ 0.105R, ফলে **খরচের পরে −0.067R/trade**।
- সেরা জোড়ার t = 1.6, অথচ পাস করতে লাগে 3.34। **একটাও পাস করেনি।**

**শিক্ষা:** শুধু বেশি trade নিলেই শেখা হয় না। trade বাড়লে খরচও বাড়ে, আর কম data থেকে "শেখা" মানে আসলে ভাগ্য মুখস্থ করা (পুরোনো ML/RL bot ঠিক এটাই করেছিল)। Shadow learning আসল ঝুঁকি ছাড়াই data জমায়, আর **প্রমাণ পেলে তবেই** কিছু বদলায়। কয়েক মাস চললে হয় একটা টেকসই variant পাওয়া যাবে, নয়তো পরিষ্কার হবে যে এই বাজারে এই নিয়মে edge নেই। দুটো উত্তরই মূল্যবান।

```bash
python learning/learn.py             # এখন পর্যন্ত কী শিখেছে (রিপোর্ট)
python learning/learn.py --backfill  # ঐতিহাসিক data-য় test (promotion-এ গোনা হয় না)
```

> ⚠️ এটা বিনিয়োগ পরামর্শ নয়। কোনো bot লাভের নিশ্চয়তা দেয় না।
