# OTC archive findings (live bridge, v3.7)

Data: BRLUSD_otc 1-minute candles from the user's Quotex demo session via the 📦 archive → Supabase `qx-live-bridge`.
42,836 contiguous candles, 2026-11-10 11:48 → 2026-12-10 05:43 UTC (29.75 days), **0 gaps**.
Archive stopped (old v3.7 logic: 4 empty pages at the same timestamp) ~30 days back → Quotex appears to keep
≈30 days of 1-minute OTC history. v3.7.1 probes 80 h further back to rule out a gap.

## Model (shipped ENS v3.2, gold-trained), evaluated in-browser on every archived candle
| level | n | correct | BE @94% |
|---|---|---|---|
| all | 38,443 | 49.88% | 51.5% |
| c5 (top 5%) | 839 | 51.6% (95% CI ≈ 48.2–55.0) | 51.5% |
| c2 | 162 | 44.4% | |
| c1 | 59 | 45.8% | |
| c05 | 36 | 47.2% | |
→ No edge. Stronger levels are *worse*, i.e. the gold-trained confidence does not transfer to OTC.

## Simple structure (SQL over all 42,836)
- up 48.15%, flat 3.31% (non-flat: up 49.8%)
- next candle same direction: 49.84%; after 2/3/4/5 same: 49.44 / 49.81 / 50.29 (n=4639) / 50.39 (n=2288)
- return autocorrelation lag-1: −0.0031
- open == previous close: 61.5% (synthetic feed; not predictive by itself)
- long-wick rejection (wick > 2×body → next opposite): 51.01% (n=10,019; z≈2.0, multiple-testing → noise)
- body-size deciles, minute-of-5, day-of-week: all within ±1.5 pp of 50%
- hour of day (24 buckets): one outlier, **09 UTC "same direction" 53.43%** (n=1660, z≈2.8);
  first half 53.09% (n=842), second half 53.79% (n=818). With 48 tests, Bonferroni z≈3.2 → not significant yet.
  Candidate to verify on other assets (out-of-sample) before believing.

## Conclusion so far
BRLUSD_otc behaves like a fair random walk at 1-minute horizon. Payout 93–94% needs ≥51.5% accuracy; nothing
robust reaches it. Next: archive 30 days of 3–4 more OTC assets and test the 09-UTC persistence and the
wick effect strictly out-of-sample.
