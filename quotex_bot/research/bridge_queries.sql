-- 🛰 লাইভ ব্রিজ — এজেন্ট/ব্যবহারকারী যে কোয়েরিগুলো চালায় (Supabase project: qx-live-bridge)
-- টেবিল: candles(device, sym, t, o,h,l,c, n, payout, inserted_at), events(id, device, kind, at, data jsonb)
-- anon কোনো টেবিল পড়তে পারে না; শুধু qx_candles()/qx_event() ফাংশন দিয়ে লেখে।

-- ১) কোন অ্যাসেটে কত ক্যান্ডেল, শেষ কখন
select sym, count(*) n, to_timestamp(max(t)) last_candle, round(avg(payout)::numeric, 2) payout
from candles group by sym order by n desc;

-- ২) সর্বশেষ স্ট্যাটাস (খোলা চার্ট, পূর্বাভাস, স্ব-পরীক্ষা, payout অনুযায়ী ফল)
select at, data->>'active' active, data->'pred' pred, data->'selftest' selftest, data->'band' band
from events where kind = 'status' order by at desc limit 1;

-- ৩) সিগন্যালের ফল
select data->>'sym' sym, data->>'kind' kind, (data->>'dir')::int dir, (data->>'payout')::float payout, (data->>'res')::int res, at
from events where kind = 'signal' order by at desc limit 50;

-- ৪) মডেল-যাচাইয়ের জন্য CSV-র মতো রপ্তানি (node research/eval_qx_csv.js দিয়ে চালানো যায়)
select to_char(to_timestamp(t) at time zone 'UTC', 'YYYY-MM-DD HH24:MI:SS') time_utc, sym symbol, o open, h high, l low, c close, n ticks
from candles order by sym, t;

-- ===== v3.7 📦 archive =====
-- archive progress + in-browser self-test (latest status)
select at, data->'arch'->>'on' on_, data->'arch'->>'days' days, data->'arch'->>'up' uploaded, data->'arch'->>'queue' queue,
       data->'arch'->'agg' agg, data->'arch'->'syms' syms
from events where kind = 'status' order by at desc limit 1;

-- coverage per asset: how far back, gaps
select sym, count(*) n, to_timestamp(min(t)) oldest, to_timestamp(max(t)) newest,
       round((max(t) - min(t)) / 60.0 + 1 - count(*)) missing_minutes
from candles group by sym order by n desc;

-- storage used (guard rejects inserts above 400MB)
select pg_size_pretty(pg_database_size(current_database())) db, pg_size_pretty(pg_total_relation_size('candles')) candles;

-- direction persistence by hour of day (UTC), all assets
with x as (select sym, t, sign(c - o) d, lag(sign(c - o)) over (partition by sym order by t) d1,
                  lag(t) over (partition by sym order by t) tp from candles)
select extract(hour from to_timestamp(t)) hr, count(*) n, round(100.0 * avg((d = d1)::int), 2) same_dir_pct
from x where d <> 0 and d1 <> 0 and t - tp = 60 group by 1 order by 1;
