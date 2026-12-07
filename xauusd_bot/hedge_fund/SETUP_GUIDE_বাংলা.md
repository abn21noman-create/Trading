# 🏆 সম্পূর্ণ Setup গাইড — Gold AI Trading System (Final)

আপনার হেজ ফান্ড-গ্রেড সিস্টেম: **১০০% আসল live data**, **২৪টি indicator**,
**৮টি AI/ML algorithm**, **সুন্দর web dashboard**, **multi-pair**, সব **ফ্রি**
আপনার ল্যাপটপে। কোনো নকল/synthetic data নেই।

---

# ⚡⚡ সবচেয়ে দরকারি — কোন Terminal-এ কোন Command (copy-paste)

> 💡 **মোট ১টা terminal-ই যথেষ্ট।** `run_all.py` নিজেই engine + dashboard
> দুটোই চালায়। (চাইলে আলাদা কিছু দেখতে ২য় terminal খুলতে পারেন — বাধ্যতামূলক নয়।)

## 🟢 প্রথমবার (শুধু একবার) — সব **Terminal #1**-এ, এই ক্রমে

VS Code-এ `hedge_fund` ফোল্ডার খুলুন → মেনু **Terminal → New Terminal**।
তারপর নিচের command **একটা একটা করে** দিন (প্রতিটার পর Enter, শেষ হওয়া
পর্যন্ত অপেক্ষা করে তবেই পরেরটা):

```
pip install -r requirements.txt
```
```
pip install torch
```
```
python doctor.py
```
```
python data/download_history.py
```
```
python data/news_download.py
```
```
python tune_best.py
```
```
python run_all.py
```
- এরপর Telegram-এ **@goldarenanomanbot**-কে একবার **"hi"** পাঠান
- ব্রাউজারে খুলুন → **http://localhost:8080**

⏱️ সময়: download ~১-২ min · `tune_best.py` ~৩-৫ min · `run_all.py` চলতেই
থাকবে (এটাই আপনার bot — বন্ধ করতে `Ctrl + C`)।

## 🔁 প্রতিবার চালাতে (পরের দিন থেকে) — **Terminal #1**

শুধু **একটা** command:
```
python run_all.py
```
→ ব্রাউজারে **http://localhost:8080** → Gold ✅ টিক করা থাকবে → trade চলবে।

## 🖥️ (ঐচ্ছিক) ২য় Terminal লাগে কখন?

`run_all.py`-ই সব করে, তাই সাধারণত লাগে না। তবে চাইলে আলাদা **Terminal #2**-এ
এগুলো চালাতে পারেন (run_all চলা অবস্থায়):
```
python doctor.py          ← সিস্টেম আবার চেক করতে
```
```
python run_backtest.py    ← নতুন report.html বানাতে
```

---

## 📦 কী কী আছে (সংক্ষেপে)

**Data:** MT5 (আসল broker) → yfinance (ফ্রি) — কোনো নকল data নেই।

**২৪টি Indicator:** RSI, MACD, Bollinger, ATR, EMA, momentum, lags,
Stochastic, ADX, CCI, Williams %R, MFI, VWAP, ROC, OBV ...

**৮টি Algorithm:** Trend, Reversion, XGBoost ML, LSTM/Transformer (Deep),
Breakout/StatArb/Grid, RL (DQN), PPO, Ensemble (stacking), Adaptive auto-weight।

**Dashboard:** ব্রাউজারে — pair select (checkbox), প্রতি pair-এর analysis
(up/down, কত%, কত ঘণ্টা, কত$ target), AI breakdown, Pause/Close।

**সুরক্ষা:** SL/TP, partial-TP, trailing, break-even, drawdown stop, daily
loss limit, session/spread/news filter, profit-এ auto close।

**ঐচ্ছিক AI agent:** Hermes/Llama (লোকাল LLM) দিয়ে খবর বিশ্লেষণ।

---

# 🔧 অংশ ১ — প্রথমবার ইনস্টল (একবারই, ~১৫ মিনিট)

### ধাপ 1: Python
- https://www.python.org/downloads/ থেকে ইনস্টল
- ⚠️ ইনস্টলের সময় **"Add Python to PATH"** বক্সে টিক দিন

### ধাপ 2: MetaTrader 5 (Exness)
- Exness থেকে MT5 ডাউনলোড ও ইনস্টল করুন
- আপনার **Exness Demo account** দিয়ে **login করে রাখুন**
- (login করা না থাকলে সিস্টেম yfinance দিয়ে চলবে, কিন্তু MT5 সবচেয়ে ভালো)

### ধাপ 3: VS Code + ফোল্ডার
- https://code.visualstudio.com/ ইনস্টল করুন
- VS Code → File → Open Folder → **hedge_fund** ফোল্ডার খুলুন

### ধাপ 4: সব library ইনস্টল (Terminal-এ)
VS Code-এ Terminal খুলুন (Terminal → New Terminal), একে একে চালান:
```
pip install -r requirements.txt
```
```
pip install torch
```
> `torch` একটু বড় (~২০০MB), কিন্তু এটাই Deep/RL/PPO-এর **আসল neural network**
> চালায়। না দিলেও সিস্টেম হালকা সংস্করণে চলবে।

### ধাপ 5: Telegram (ঐচ্ছিক কিন্তু সুবিধাজনক)
- Telegram-এ **@goldarenanomanbot** খুঁজে **"hi"** পাঠান (chat_id auto-detect হবে)

### ধাপ 6 (ঐচ্ছিক): AI agent — লোকাল ফ্রি LLM
শুধু যদি LLM দিয়ে খবর বিশ্লেষণ চান (৮GB+ RAM লাগে):
- https://ollama.com থেকে Ollama ইনস্টল করুন
- Terminal-এ: `ollama pull hermes3`  তারপর `ollama serve`
- `settings.py`-তে: `ai_agent.enabled = True`
> না করলেও সমস্যা নেই — keyword fallback এমনিতেই চলে।

---

# ▶️ অংশ ২ — প্রথমবার চালানো (ক্রম অনুযায়ী)

সব একটা terminal-এ, এই ক্রমে:

| ক্রম | Command | কী করে | সময় |
|------|---------|--------|------|
| 1 | `python doctor.py` | সব ঠিক আছে কিনা চেক | ১০s |
| 2 | `python data/download_history.py` | বহু বছরের আসল data নামায় | ১-২ min |
| 3 | `python data/news_download.py` | আসল FOMC/NFP/CPI calendar | ১০s |
| 4 | `python tune_best.py` | 🏆 সেরা AI config বেছে নেয় | ৩-৫ min |
| 5 | `python run_backtest.py` | যাচাই → report.html খুলুন | ৩০s |
| 6 | `python run_all.py` | 🚀 **সব চালু** (engine+dashboard) | চলতে থাকবে |

তারপর ব্রাউজারে **http://localhost:8080** খুলুন।

> 💡 **তাড়াহুড়ো থাকলে:** শুধু ধাপ 6 (`python run_all.py`) চালালেই হবে —
> এটা data/best-params নিজে নামিয়ে নেয়। কিন্তু প্রথমবার ধাপ 1-5 করলে
> সিস্টেম সবচেয়ে ভালো অবস্থায় থাকে।

---

# 📊 অংশ ৩ — Dashboard ব্যবহার (http://localhost:8080)

1. **Pair বাছুন:** টেবিলের বাঁয়ে ☑️ checkbox — যেগুলো টিক দেবেন **শুধু সেগুলোই
   trade হবে** (১টা টিক = ১টা, ৩টা টিক = ৩টা)।
2. **Analysis দেখুন:** প্রতি pair-এ direction (UP/DOWN), সম্ভাবনা %, কত ঘণ্টা
   টিকবে, কত $ পর্যন্ত যাবে, RSI, trend, AI breakdown।
3. **নিয়ন্ত্রণ বাটন:** ⏸️ Pause · ▶️ Resume · 🔻 Close All · ✅ সব Trade।
4. profit-এ **অটো close** হয়, সব risk management নিজে চলে।

---

# 🔁 অংশ ৪ — প্রতিবার চালাতে (পরের দিন থেকে)

প্রথমবার ইনস্টল হয়ে গেলে, **প্রতিদিন শুধু একটা command:**
```
python run_all.py
```
তারপর ব্রাউজারে **http://localhost:8080** → pair টিক দিন → হয়ে গেল! ✅

**বন্ধ করতে:** terminal-এ `Ctrl + C`

### সপ্তাহে একবার (ঐচ্ছিক, সিস্টেম আরও ভালো রাখতে):
```
python data/download_history.py     # নতুন data
python tune_best.py                 # নতুন সেরা config
```
> এটা না করলেও চলবে — live bot নিজে থেকেই প্রতি ৭ দিনে re-optimize করে।

---

# 📱 অংশ ৫ — ফোন থেকে নিয়ন্ত্রণ (Telegram)

bot চালু থাকলে @goldarenanomanbot-এ লিখুন:
```
/status /balance /positions /pause /resume /closeall /stop /help
```
সাথে প্রতি trade-এ alert, প্রতি সপ্তাহে performance report পাবেন।

---

# 🟢 অংশ ৬ — Demo থেকে Live-এ যাওয়া

কয়েকদিন DRY_RUN (paper)-এ ভালো ফল দেখে:
1. `settings.py`-তে `mt5.password = "আপনার-MT5-password"` বসান
2. `settings.py`-তে `exec.dry_run = False` করুন
3. MT5 terminal খোলা ও login রাখুন → `python run_all.py`

এবার Exness Demo-তে আসল trade হবে (ভার্চুয়াল টাকা, ঝুঁকি নেই)।

---

# ⚙️ অংশ ৭ — গুরুত্বপূর্ণ সেটিং (`settings.py`)

| সেটিং | কাজ | ডিফল্ট |
|-------|-----|--------|
| `exec.dry_run` | True=paper, False=আসল order | True |
| `data.symbols` | watchlist (সব pair) | Gold+forex+crypto+indices |
| `data.history_years` | training data কত বছর | 10 |
| `risk.risk_per_trade` | প্রতি trade-এ রিস্ক | 0.4% |
| `risk.max_open_trades` | একসাথে সর্বোচ্চ trade | 5 |
| `alpha.use_deep/use_rl/use_ppo` | কোন AI চালু | True |
| `ai_agent.enabled` | LLM news agent | False |
| `mt5.password` | Live-এর জন্য | (ফাঁকা) |

---

# 💻 অংশ ৮ — ফ্রি ও ল্যাপটপে চলবে?

✅ **হ্যাঁ, সব ফ্রি ও ল্যাপটপে চলে:**
- Python, MT5, yfinance, scikit-learn, xgboost, torch — সব **ফ্রি**
- আসল data: MT5/yfinance **ফ্রি**, কোনো paid API লাগে না
- **সাধারণ ল্যাপটপ (8GB RAM) যথেষ্ট** — torch CPU-তে চলে
- শুধু **লোকাল LLM (Hermes)** চালালে 8GB+ RAM ও একটু ধীর (তাই ঐচ্ছিক)

---

# 🩺 সমস্যা হলে

- `python doctor.py` চালান — কী ঠিক/ভুল বলে দেয়
- **"আসল data নেই"** → MT5 login করুন বা `pip install yfinance`
- **torch ইনস্টল হচ্ছে না** → বাদ দিন; সিস্টেম fallback-এ চলবে
- **dashboard খুলছে না** → http://localhost:8080 (run_all.py চালু আছে কিনা দেখুন)

---

# 🔴 অবশ্যই মনে রাখবেন

1. **Demo** = ভার্চুয়াল টাকা, ঝুঁকি নেই। backtest ফল ভবিষ্যতের গ্যারান্টি নয়।
2. **কোনো সিস্টেম "লস ছাড়া" trade করে না** — এটা লস কমায়, প্রফিট রক্ষা করে।
3. **নিরাপত্তা:** Telegram token প্রকাশ্যে এসেছিল → @BotFather → `/revoke` →
   নতুন token নিয়ে `settings.py`-তে বসান।
4. Live-এ যাওয়ার আগে অনেকদিন Demo-তে চালিয়ে দেখুন।

---

## ⚡ এক নজরে — সবচেয়ে দরকারি command

```
# প্রথমবার (একবার):
pip install -r requirements.txt
pip install torch

# প্রতিবার চালাতে:
python run_all.py          → http://localhost:8080

# সিস্টেম উন্নত করতে (সপ্তাহে একবার, ঐচ্ছিক):
python tune_best.py
```

শুভকামনা! 🍀 — টেকনিক্যাল বিস্তারিত: `ARCHITECTURE_বাংলা.md`
