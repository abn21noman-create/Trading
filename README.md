# পেপার-ট্রেডিং কন্ট্রোল সিস্টেম (Paper-Trading Only v1.1)

> **গুরুত্বপূর্ণ সতর্কতা:** এই প্রজেক্টের প্রথম সংস্করণ সম্পূর্ণ **পেপার-ট্রেডিং ও সিমুলেশন** ভিত্তিক। এতে কোনো বাস্তব ব্রোকার অর্ডার সংযুক্ত নেই, কোনো আসল অর্থ ঝুঁকিতে নেই, এবং কোনো ট্রেডিং স্ট্র্যাটেজিতে **লাভের কোনো নিশ্চয়তা (guaranteed profit)** নেই।

একটি পরিষ্কার, নতুন করে তৈরি (fresh), নিরাপদ ও রানযোগ্য অটোমেটেড ট্রেডিং রিসার্চ ও পেপার-ট্রেডিং প্ল্যাটফর্ম—যেখানে **বাংলা রেসপন্সিভ ড্যাশবোর্ড (`frontend/`)**, **FastAPI ব্যাকএন্ড ও স্বাধীন ঝুঁকি ইঞ্জিন (`backend/`)**, এবং **পৃথক ব্যাকগ্রাউন্ড ওয়ার্কার (`backend/app/worker.py`)** আলাদাভাবে ডিজাইন করা হয়েছে।

---

## মূল বৈশিষ্ট্য

1. **সম্পূর্ণ পেপার-ট্রেডিং ও হার্ড লাইভ-লক (`PAPER_ONLY_BUILD = True`)**:
   - লাইভ ট্রেডিং ডিফল্টে ও কোড-লেভেলে বন্ধ। লাইভ মোড চালুর যেকোনো চেষ্টা `HTTP 403` দিয়ে ব্লক হয় এবং অডিট লগে রেকর্ড থাকে।
2. **এজেন্ট থেকে সম্পূর্ণ স্বাধীন ঝুঁকি ইঞ্জিন (`backend/app/risk_engine.py`)**:
   - সর্বোচ্চ পজিশন সীমা (% ইকুইটি)
   - লিভারেজ ও শর্ট-সেলিং কঠোরভাবে বন্ধ (`1.0x` হার্ড লক)
   - দৈনিক ক্ষতি সীমা → স্বয়ংক্রিয় স্টপ (Auto-Stop)
   - সর্বোচ্চ ড্রডাউন → কিল সুইচ (Kill Switch)
   - স্টেল মার্কেট ডেটা ও ধারাবাহিক API ত্রুটি → অটো-স্টপ (ড্যাশবোর্ডে সরাসরি **Safety Drill** বাটন দিয়ে পরীক্ষা করা যায়!)
   - ম্যানুয়াল **জরুরি স্টপ (Emergency Stop)** বাটন
3. **প্রথমে ৪টি বেসলাইন স্ট্র্যাটেজি (+ ATR পজিশন সাইজিং), তারপর যাচাইকৃত RL স্যান্ডবক্স**:
   - ৪টি স্বচ্ছ বেসলাইন: `SMA Crossover (10/30)`, `RSI Mean-Reversion (14)`, `MACD Trend (12/26/9) + ATR সাইজিং`, এবং `Bollinger Bands (20, 2σ) + ATR সাইজিং`।
   - পরীক্ষামূলক `RL Q-Learning Sandbox` শুরুতে `UNVERIFIED` থাকে এবং **Walk-Forward Validation** পাস না করা পর্যন্ত পেপার-ট্রেডিংয়েও নির্বাচন করা যায় না।
4. **কোয়ান্ট ল্যাব: ব্যাকটেস্ট, ৪-বেসলাইন তুলনা, Walk-Forward, Monte Carlo ও কাস্টম CSV**:
   - নিজস্ব ঐতিহাসিক OHLCV CSV আপলোড (`CUSTOM-CSV`) এবং নমুনা CSV ডাউনলোড।
   - কমিশন ফি (`bps`) ও স্লিপেজ (`bps`) হিসাবসহ গ্রস বনাম নিট রিটার্ন তুলনা এবং ৪টি বেসলাইনের পাশাপাশি রিপোর্ট।
   - Look-ahead bias এড়াতে সিগন্যালের পরের বারের Open দামে অর্ডার ফিল হয়।
   - রোলিং Train → অদেখা Out-of-Sample Test ফোল্ড, ওভারফিটিং গ্যাপ ও প্রোমোশন গেট।
   - **Monte Carlo স্ট্রেস টেস্ট (২৫০–১০০০ পাথ):** P5/P50/P95 ইকুইটি ফ্যান চার্ট, রিটার্ন হিস্টোগ্রাম, ৯৫% worst drawdown, এবং কিল-সুইচ ছোঁয়ার সম্ভাবনা।
5. **অপরিবর্তনীয় অডিট লগ ও Supabase-প্রস্তুত স্কিমা**:
   - লোকালে শূন্য-সেটআপে SQLite চলে; প্রোডাকশনে `supabase/migrations/001_initial_schema.sql` ও `002_add_monte_carlo_run_type.sql` ব্যবহার করে Supabase PostgreSQL-এ নেওয়া যাবে।

---

## প্রজেক্ট স্ট্রাকচার

```text
Trading/
├── backend/                     # Python 3.11 + FastAPI + SQLite + Independent RiskEngine
│   ├── app/
│   │   ├── main.py              # REST API (`/api/*`)
│   │   ├── worker.py            # আলাদা Background Worker (Railway/Render/Fly.io/VPS)
│   │   ├── risk_engine.py       # স্বাধীন ঝুঁকি ইঞ্জিন ও কিল-সুইচ
│   │   ├── paper_engine.py      # পেপার-ট্রেডিং সিমুলেটর
│   │   ├── backtest.py          # ফি ও স্লিপেজ সহ ব্যাকটেস্টার ও ৪-বেসলাইন তুলনা
│   │   ├── walk_forward.py      # Walk-Forward ভ্যালিডেশন ও RL প্রোমোশন গেট
│   │   ├── monte_carlo.py       # Bootstrap Monte Carlo টেইল-রিস্ক ও স্ট্রেস টেস্ট
│   │   ├── market_data.py       # ঐতিহাসিক CSV আপলোড + সিমুলেটেড মাল্টি-রেজিম ডেটা
│   │   ├── database.py          # SQLite স্টোর (অডিট লগ append-only) + Supabase sync
│   │   └── strategies/          # Read-only ৪টি বেসলাইন (+ ATR) ও RL স্যান্ডবক্স এজেন্ট
│   ├── data/sample_ohlcv.csv    # নমুনা ঐতিহাসিক OHLCV ডেটাসেট
│   ├── tests/                   # ২২টি অটোমেটেড Pytest ইউনিট ও API টেস্ট
│   ├── Dockerfile               # API ও আলাদা Worker ডিপ্লয়মেন্টের জন্য
│   └── requirements.txt
├── frontend/                    # React + TypeScript + Vite + Tailwind + বাংলা রেসপন্সিভ UI
│   ├── src/
│   │   ├── api/client.ts        # Relative `/api` ক্লায়েন্ট (কোনো localhost হার্ডকোড নেই)
│   │   └── components/          # ড্যাশবোর্ড, চার্ট, ঝুঁকি মনিটর, কোয়ান্ট/RL ল্যাব, অডিট, কমপ্লায়েন্স
│   └── vercel.json              # Vercel ফ্রন্টএন্ড ডিপ্লয়মেন্ট কনফিগ
├── supabase/migrations/
│   ├── 001_initial_schema.sql   # Supabase PostgreSQL স্কিমা ও RLS পলিসি
│   └── 002_add_monte_carlo_run_type.sql # Monte Carlo রান-টাইপ মাইগ্রেশন
├── docs/
│   ├── ARCHITECTURE.md          # সিস্টেম আর্কিটেকচার (বাংলা)
│   ├── COMPLIANCE_BANGLADESH.md # বাংলাদেশ রেগুলেশন ও লাইভ-পূর্ববর্তী চেকলিস্ট
│   └── WORKER_HOSTING.md        # Vercel বনাম Background Worker হোস্টিং গাইড
├── scripts/dev.sh               # এক কমান্ডে লোকালি চালানোর স্ক্রিপ্ট
└── .env.example                 # এনভায়রনমেন্ট ভেরিয়েবল টেমপ্লেট (কোনো সিক্রেট নেই)
```

---

## কীভাবে লোকালি রান করবেন (নতুনদের জন্য সহজ গাইড)

### পূর্বশর্ত
- **Python 3.11+** এবং **Node.js 20+** ইনস্টল থাকতে হবে।

### ধাপ ১: এনভায়রনমেন্ট ফাইল তৈরি করুন (ঐচ্ছিক—ডিফল্টেই কাজ করবে)
```bash
cp .env.example .env
```

### ধাপ ২: এক কমান্ডে চালু করুন (Mac/Linux)
```bash
chmod +x scripts/dev.sh
./scripts/dev.sh
```

### অথবা আলাদা দুটি টার্মিনালে চালান (Windows / Mac / Linux)

**টার্মিনাল ১ — ব্যাকএন্ড (FastAPI):**
```bash
python3 -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r backend/requirements.txt
cd backend
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

**টার্মিনাল ২ — ফ্রন্টএন্ড (বাংলা ড্যাশবোর্ড):**
```bash
cd frontend
npm install
npm run dev
```

এরপর ব্রাউজারে খুলুন: `http://localhost:5173`

### টেস্ট চালানো
```bash
PYTHONPATH=backend .venv/bin/pytest -v backend/tests
cd frontend && npm run build
```

---

## এখন কী কী সিমুলেটেড / ডেমো (Mock) এবং কী কী আসল?

- **আসল ইঞ্জিনিয়ারিং লজিক**: স্বাধীন ঝুঁকি ইঞ্জিন, লিভারেজ/লাইভ হার্ড-লক, ফি ও স্লিপেজসহ ব্যাকটেস্টার, অ্যান্টি-লুক-অ্যাহেড এক্সিকিউশন, Walk-Forward ওভারফিটিং পরীক্ষা, SQLite পার্সিস্টেন্স, অপরিবর্তনীয় অডিট লগ, REST API ও বাংলা রেসপন্সিভ UI।
- **সিমুলেটেড / শিক্ষামূলক অংশ**:
  - মার্কেট ডেটা (`SIM-IDX`, `SIM-TECH`, `SIM-GOLD`) সিমুলেটেড ঐতিহাসিক OHLCV ডেটা—কোনো লাইভ ব্রোকার বা এক্সচেঞ্জ ফিড নয়।
  - অর্ডার এক্সিকিউশন পেপার সিমুলেশন—কোনো বাস্তব অর্থ লেনদেন হয় না।
  - `RL Sandbox` একটি শিক্ষামূলক ট্যাবুলার Q-Learning প্রোটোটাইপ—বাস্তব ফান্ড-গ্রেড মডেল নয়।

---

## আরও পড়ুন
- [সিস্টেম আর্কিটেকচার](docs/ARCHITECTURE.md)
- [বাংলাদেশ কমপ্লায়েন্স ও নিরাপত্তা চেকলিস্ট](docs/COMPLIANCE_BANGLADESH.md)
- [Vercel বনাম Background Worker হোস্টিং](docs/WORKER_HOSTING.md)
