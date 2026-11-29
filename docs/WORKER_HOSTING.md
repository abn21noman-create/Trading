# ডিপ্লয়মেন্ট গাইড: Vercel (Frontend) বনাম Background Worker Hosting

## ১. কেন Vercel-এ নিরবচ্ছিন্ন Trading Worker চালানো যাবে না?

**Vercel** ফ্রন্টএন্ড (React/Vite/Next.js) হোস্ট করার জন্য দারুণ, কিন্তু এটি **Serverless / Edge** প্ল্যাটফর্ম:
- প্রতিটি রিকোয়েস্টের নির্দিষ্ট সময়সীমা (timeout) থাকে।
- এখানে কোনো নিরবচ্ছিন্ন `while True` লুপ বা WebSocket ডেটা স্ট্রিম সারাক্ষণ চালু রাখা যায় না।
- ফলে ডেটা স্টেলনেস মনিটরিং, পজিশন ওয়াচডগ এবং কিল-সুইচ Vercel ফাংশনের ভেতর নির্ভরযোগ্যভাবে কাজ করবে না।

---

## ২. প্রস্তাবিত পৃথক আর্কিটেকচার (Recommended Split Deployment)

| উপাদান | কাজ | উপযুক্ত হোস্টিং |
|---|---|---|
| **Frontend Dashboard** (`frontend/`) | বাংলা রেসপন্সিভ UI, চার্ট, ঝুঁকি কন্ট্রোল ও অডিট ভিউ | **Vercel** (`Root Directory: frontend`) |
| **Backend API** (`backend/app/main.py`) | REST API, ব্যাকটেস্ট, Walk-Forward ও কন্ট্রোল এন্ডপয়েন্ট | **Railway** / **Render Web Service** / **Fly.io** / **VPS** |
| **Continuous Paper Worker** (`backend/app/worker.py`) | নিরবচ্ছিন্ন মার্কেট ফিড রিড, ঝুঁকি চেক, হার্টবিট ও পেপার লুপ | **Railway Worker** / **Render Background Worker** / **Fly.io Machine** / **VPS (systemd/Docker)** |
| **Database & Audit Logs** (`supabase/migrations/001_initial_schema.sql`) | পেপার ট্রেড, ইকুইটি হিস্ট্রি, ভ্যালিডেশন ও অপরিবর্তনীয় অডিট লগ | **Supabase (PostgreSQL)** (লোকাল ডেভ-এ SQLite) |

---

## ৩. নিরাপদ Environment Secrets কনফিগারেশন

1. **Vercel (Frontend)**-এ শুধুমাত্র পাবলিক ব্যাকএন্ড URL দিন:
   - `VITE_API_BASE_URL=https://your-backend-service.example.com`
   - ফ্রন্টএন্ডে কখনোই কোনো secret key বা broker credential দেবেন না!
2. **Backend / Worker Host (Railway / Render / Fly.io / VPS)**-এ রাখুন:
   - `TRADING_MODE=paper`
   - `LIVE_TRADING_ENABLED=false`
   - `SUPABASE_URL` ও `SUPABASE_SERVICE_ROLE_KEY` (প্রোজেক্টের encrypted secrets-এ)
   - `CORS_ORIGINS=https://your-vercel-dashboard.vercel.app`
3. **Docker দিয়ে Worker চালানোর উদাহরণ**:
   ```bash
   cd backend
   docker build -t paper-trading-backend .
   # API সার্ভার:
   docker run -p 8000:8000 --env-file ../.env paper-trading-backend
   # আলাদা Background Worker:
   docker run --env-file ../.env paper-trading-backend python -m app.worker
   ```
