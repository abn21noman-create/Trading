# Trading — XAUUSD / Multi-pair Hedge-Fund Style Bot (MT5 + Exness)

Google Drive-এর `Trading.rar` থেকে আনা মূল কোড: [`xauusd_bot/hedge_fund/`](xauusd_bot/hedge_fund/)

⭐ **নতুন (v2):** গবেষণা + সব bug fix + নতুন সহজ strategy — [`docs/RESEARCH_AND_FIX_বাংলা.md`](docs/RESEARCH_AND_FIX_বাংলা.md)
একমাত্র চালানোর command: `cd xauusd_bot/hedge_fund && python bot.py` (শুধু DEMO, ডিফল্ট DRY_RUN)

📋 আগের কোড রিভিউ ও ব্যাকটেস্ট রিপোর্ট: [`docs/CODE_REVIEW_AND_BACKTEST_বাংলা.md`](docs/CODE_REVIEW_AND_BACKTEST_বাংলা.md)

শুরু করতে পড়ুন: [`xauusd_bot/hedge_fund/শুরু_এখানে.md`](xauusd_bot/hedge_fund/শুরু_এখানে.md) ও [`SETUP_GUIDE_বাংলা.md`](xauusd_bot/hedge_fund/SETUP_GUIDE_বাংলা.md)

🧪 **আলাদা প্রজেক্ট — Quotex (binary options) গবেষণা + সিগন্যাল/পেপার বট:** [`quotex_bot/README_বাংলা.md`](quotex_bot/README_বাংলা.md) (শুধু ডাটা পড়ে, আসল অর্ডার পাঠায় না)

## নিরাপত্তা
- MT5 password, Telegram token ইত্যাদি **কোডে নেই** — `xauusd_bot/hedge_fund/.env.example` কপি করে `.env` বানিয়ে সেখানে বসান (`.env` GitHub-এ যায় না)।
- শুধুমাত্র **Demo account** ব্যবহার করুন। ট্রেডিংয়ে মূলধন হারানোর ঝুঁকি আছে; কোনো বট লাভের নিশ্চয়তা দেয় না।
