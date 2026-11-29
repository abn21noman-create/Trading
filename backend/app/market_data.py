"""Simulated and historical OHLCV market data provider (Paper-Trading Only).

Supports:
1. Built-in deterministic multi-regime datasets (SIM-IDX, SIM-TECH, SIM-GOLD).
2. User-uploaded historical OHLCV CSV (`CUSTOM-CSV`) with strict schema & sanity
   validation for offline backtesting, Walk-Forward validation, and Monte Carlo drills.
"""

from __future__ import annotations

import csv
import io
import math
import random
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

from app.models import Bar, SymbolId


DATA_DIR = Path(__file__).resolve().parent.parent / "data"
SAMPLE_CSV_PATH = DATA_DIR / "sample_ohlcv.csv"
CUSTOM_CSV_PATH = DATA_DIR / "custom_upload.csv"

BASE_SYMBOL_CATALOG: list[dict[str, str]] = [
    {
        "id": "SIM-IDX",
        "name_bn": "সিমুলেটেড মার্কেট ইনডেক্স (SIM-IDX)",
        "profile_bn": "মাঝারি ভোলাটিলিটি · ট্রেন্ড ও কারেকশন সাইকেল (ডিফল্ট)",
    },
    {
        "id": "SIM-TECH",
        "name_bn": "সিমুলেটেড গ্রোথ/টেক (SIM-TECH)",
        "profile_bn": "উচ্চ ভোলাটিলিটি · দ্রুত মুভমেন্ট ও বড় ড্রডাউন টেস্ট",
    },
    {
        "id": "SIM-GOLD",
        "name_bn": "সিমুলেটেড গোল্ড/কমোডিটি (SIM-GOLD)",
        "profile_bn": "তুলনামূলক স্থিতিশীল · রেঞ্জ-বাউন্ড ও মিন-রিভার্শন",
    },
]

# Backward-compatible export
SYMBOL_CATALOG = BASE_SYMBOL_CATALOG

_SYMBOL_SPECS: dict[str, dict[str, float | int]] = {
    "SIM-IDX": {"seed": 101, "start": 100.0, "base_vol": 0.0085, "drift": 0.00025, "cycle_amp": 0.0018},
    "SIM-TECH": {"seed": 202, "start": 250.0, "base_vol": 0.0145, "drift": 0.00035, "cycle_amp": 0.0030},
    "SIM-GOLD": {"seed": 303, "start": 1800.0, "base_vol": 0.0055, "drift": 0.00012, "cycle_amp": 0.0014},
    "CUSTOM-CSV": {"seed": 404, "start": 100.0, "base_vol": 0.0090, "drift": 0.00010, "cycle_amp": 0.0015},
}

_CUSTOM_CSV_META: Optional[dict[str, Any]] = None


def generate_historical_bars(symbol: SymbolId = "SIM-IDX", count: int = 640) -> list[Bar]:
    """Generate deterministic multi-regime OHLCV bars (bull, sideways, crash, recovery)."""
    spec = _SYMBOL_SPECS.get(symbol, _SYMBOL_SPECS["SIM-IDX"])
    rng = random.Random(int(spec["seed"]))
    price = float(spec["start"])
    base_vol = float(spec["base_vol"])
    base_drift = float(spec["drift"])
    cycle_amp = float(spec["cycle_amp"])

    start_dt = datetime(2025, 1, 1, 0, 0, tzinfo=timezone.utc)
    bars: list[Bar] = []

    for i in range(count):
        phase = i % 240
        if phase < 85:
            regime_drift = base_drift * 2.2
            regime_vol = base_vol * 0.9
        elif phase < 140:
            regime_drift = 0.0
            regime_vol = base_vol * 0.75
        elif phase < 185:
            regime_drift = -base_drift * 3.2
            regime_vol = base_vol * 1.55
        else:
            regime_drift = base_drift * 1.9
            regime_vol = base_vol * 1.05

        wave = math.sin(i / 18.0) * cycle_amp + math.cos(i / 43.0) * (cycle_amp * 0.6)
        shock = rng.gauss(0.0, regime_vol)
        ret = max(-0.08, min(0.08, regime_drift + wave + shock))

        open_p = price
        close_p = max(1.0, open_p * (1.0 + ret))
        wick_up = abs(rng.gauss(0.0, regime_vol * 0.45))
        wick_dn = abs(rng.gauss(0.0, regime_vol * 0.45))
        high_p = max(open_p, close_p) * (1.0 + wick_up)
        low_p = max(0.5, min(open_p, close_p) * (1.0 - wick_dn))
        volume = round(1000.0 * (1.0 + abs(ret) * 45.0) * rng.uniform(0.75, 1.35), 2)

        ts = (start_dt + timedelta(hours=i)).strftime("%Y-%m-%dT%H:%M:%SZ")
        bars.append(
            Bar(
                timestamp=ts,
                symbol=symbol,
                open=round(open_p, 4),
                high=round(high_p, 4),
                low=round(low_p, 4),
                close=round(close_p, 4),
                volume=volume,
            )
        )
        price = close_p

    return bars


def ensure_sample_csv() -> Path:
    """Create sample_ohlcv.csv if not present so users can inspect or download it."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if not SAMPLE_CSV_PATH.exists():
        bars = generate_historical_bars("SIM-IDX", count=640)
        with SAMPLE_CSV_PATH.open("w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(["timestamp", "symbol", "open", "high", "low", "close", "volume"])
            for b in bars:
                writer.writerow([b.timestamp, b.symbol, b.open, b.high, b.low, b.close, b.volume])
    return SAMPLE_CSV_PATH


def _parse_ohlcv_csv_text(csv_text: str, symbol_label: str = "CUSTOM-CSV") -> list[Bar]:
    """Parse and strictly validate OHLCV CSV text (case-insensitive column headers)."""
    cleaned = csv_text.lstrip("\ufeff").strip()
    if not cleaned:
        raise ValueError("CSV ফাইলটি খালি।")

    reader = csv.DictReader(io.StringIO(cleaned))
    if not reader.fieldnames:
        raise ValueError("CSV ফাইলে হেডার (column names) পাওয়া যায়নি।")

    header_map = {h.strip().lower(): h for h in reader.fieldnames if h}

    def pick(*aliases: str) -> Optional[str]:
        for a in aliases:
            if a in header_map:
                return header_map[a]
        return None

    col_ts = pick("timestamp", "date", "datetime", "time")
    col_open = pick("open", "o")
    col_high = pick("high", "h")
    col_low = pick("low", "l")
    col_close = pick("close", "adj close", "adj_close", "price", "c")
    col_vol = pick("volume", "vol", "v")

    if not col_close:
        raise ValueError("CSV ফাইলে অন্তত 'close' (বা 'price') কলাম থাকতে হবে।")
    if not (col_open and col_high and col_low):
        raise ValueError("CSV ফাইলে 'open', 'high', 'low', 'close' চারটি কলামই থাকতে হবে।")

    bars: list[Bar] = []
    for idx, row in enumerate(reader, start=2):
        try:
            o = float(row[col_open])
            h = float(row[col_high])
            l = float(row[col_low])
            c = float(row[col_close])
            v = float(row[col_vol]) if (col_vol and row.get(col_vol)) else 1000.0
        except (TypeError, ValueError) as exc:
            raise ValueError(f"সারি #{idx}-এ অবৈধ সংখ্যা পাওয়া গেছে: {exc}") from exc

        if not all(math.isfinite(x) for x in (o, h, l, c, v)):
            raise ValueError(f"সারি #{idx}-এ NaN বা অসীম মান আছে।")
        if min(o, h, l, c) <= 0:
            raise ValueError(f"সারি #{idx}-এ শূন্য বা ঋণাত্মক মূল্য (<= 0) অনুমোদিত নয়।")
        if h < max(o, c) - 1e-6 or l > min(o, c) + 1e-6 or h < l:
            # Normalize slight broker rounding noise only if minor; reject broken OHLC
            if h < l:
                raise ValueError(f"সারি #{idx}-এ high < low — ডেটা ত্রুটিপূর্ণ।")
            h = max(h, o, c)
            l = min(l, o, c)

        ts_raw = (row.get(col_ts) or "").strip() if col_ts else ""
        ts = ts_raw if ts_raw else f"BAR-{idx - 1:05d}"

        bars.append(
            Bar(
                timestamp=ts,
                symbol=symbol_label,
                open=round(o, 6),
                high=round(h, 6),
                low=round(l, 6),
                close=round(c, 6),
                volume=round(max(0.0, v), 2),
            )
        )
        if len(bars) > 20_000:
            raise ValueError("নিরাপত্তার জন্য সর্বোচ্চ ২০,০০০ বার পর্যন্ত CSV আপলোড অনুমোদিত।")

    if len(bars) < 80:
        raise ValueError(
            f"কমপক্ষে ৮০টি বার প্রয়োজন (আপনার ফাইলে পাওয়া গেছে {len(bars)}টি)। "
            "Walk-Forward যাচাইয়ের জন্য ২৬০+ বার ভালো।"
        )
    return bars


def parse_and_save_custom_csv(csv_text: str, filename: str) -> dict[str, Any]:
    """Validate uploaded CSV, persist locally (gitignored), and cache metadata."""
    global _CUSTOM_CSV_META
    bars = _parse_ohlcv_csv_text(csv_text, symbol_label="CUSTOM-CSV")
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with CUSTOM_CSV_PATH.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["timestamp", "symbol", "open", "high", "low", "close", "volume"])
        for b in bars:
            writer.writerow([b.timestamp, b.symbol, b.open, b.high, b.low, b.close, b.volume])

    closes = [b.close for b in bars]
    _CUSTOM_CSV_META = {
        "filename": filename,
        "bars_loaded": len(bars),
        "start_timestamp": bars[0].timestamp,
        "end_timestamp": bars[-1].timestamp,
        "min_close": round(min(closes), 4),
        "max_close": round(max(closes), 4),
        "walk_forward_ready": len(bars) >= 260,
    }
    return dict(_CUSTOM_CSV_META)


def get_custom_csv_info() -> Optional[dict[str, Any]]:
    global _CUSTOM_CSV_META
    if _CUSTOM_CSV_META is not None and CUSTOM_CSV_PATH.exists():
        return dict(_CUSTOM_CSV_META)
    if CUSTOM_CSV_PATH.exists():
        try:
            bars = load_historical_bars("CUSTOM-CSV")
            closes = [b.close for b in bars]
            _CUSTOM_CSV_META = {
                "filename": "custom_upload.csv",
                "bars_loaded": len(bars),
                "start_timestamp": bars[0].timestamp,
                "end_timestamp": bars[-1].timestamp,
                "min_close": round(min(closes), 4),
                "max_close": round(max(closes), 4),
                "walk_forward_ready": len(bars) >= 260,
            }
            return dict(_CUSTOM_CSV_META)
        except Exception:
            return None
    return None


def get_symbol_catalog() -> list[dict[str, str]]:
    catalog = list(BASE_SYMBOL_CATALOG)
    custom = get_custom_csv_info()
    if custom:
        catalog.append(
            {
                "id": "CUSTOM-CSV",
                "name_bn": f"আপলোডকৃত ঐতিহাসিক CSV ({custom['filename']})",
                "profile_bn": f"{custom['bars_loaded']}টি বার · {custom['start_timestamp']} → {custom['end_timestamp']}",
            }
        )
    return catalog


def load_historical_bars(symbol: SymbolId = "SIM-IDX") -> list[Bar]:
    """Load historical bars for a symbol (CSV-backed for SIM-IDX and CUSTOM-CSV)."""
    if symbol == "CUSTOM-CSV":
        if not CUSTOM_CSV_PATH.exists():
            raise ValueError("এখনো কোনো কাস্টম CSV আপলোড করা হয়নি। আগে ব্যাকটেস্ট ল্যাবে CSV আপলোড করুন।")
        text = CUSTOM_CSV_PATH.read_text(encoding="utf-8")
        return _parse_ohlcv_csv_text(text, symbol_label="CUSTOM-CSV")

    if symbol == "SIM-IDX":
        csv_path = ensure_sample_csv()
        bars: list[Bar] = []
        with csv_path.open("r", newline="", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            for row in reader:
                bars.append(
                    Bar(
                        timestamp=row["timestamp"],
                        symbol=row["symbol"],
                        open=float(row["open"]),
                        high=float(row["high"]),
                        low=float(row["low"]),
                        close=float(row["close"]),
                        volume=float(row["volume"]),
                    )
                )
        if bars:
            return bars
    return generate_historical_bars(symbol, count=640)


class SimulatedLiveFeed:
    """Streams simulated market bars one tick at a time for paper trading."""

    def __init__(self, symbol: SymbolId = "SIM-IDX", warmup_bars: int = 60) -> None:
        self.symbol: SymbolId = symbol
        self._warmup_bars = warmup_bars
        self._bars: list[Bar] = []
        self._cursor: int = warmup_bars
        self._rng = random.Random(999)
        self.last_tick_epoch: float = time.time()
        self._pending_api_errors: int = 0
        self.reset(symbol)

    def reset(self, symbol: SymbolId | None = None) -> None:
        if symbol is not None:
            self.symbol = symbol
        historical = load_historical_bars(self.symbol)
        self._bars = list(historical)
        self._cursor = min(self._warmup_bars, len(self._bars) - 1)
        spec = _SYMBOL_SPECS.get(self.symbol, _SYMBOL_SPECS["SIM-IDX"])
        self._rng = random.Random(int(spec["seed"]) + 500)
        self.last_tick_epoch = time.time()
        self._pending_api_errors = 0

    def history(self) -> list[Bar]:
        return self._bars[: self._cursor]

    def current_bar(self) -> Bar:
        return self._bars[self._cursor - 1]

    def inject_stale_data(self, stale_seconds: float = 120.0) -> None:
        self.last_tick_epoch = time.time() - stale_seconds

    def inject_api_errors(self, count: int = 3) -> None:
        self._pending_api_errors += count

    def next_bar(self) -> Bar:
        if self._pending_api_errors > 0:
            self._pending_api_errors -= 1
            raise RuntimeError("সিমুলেটেড মার্কেট-ডেটা API সংযোগ ব্যর্থতা (Fault Drill)")

        if self._cursor < len(self._bars):
            bar = self._bars[self._cursor]
            self._cursor += 1
        else:
            prev = self._bars[-1]
            spec = _SYMBOL_SPECS.get(self.symbol, _SYMBOL_SPECS["SIM-IDX"])
            vol = float(spec["base_vol"])
            drift = float(spec["drift"])
            ret = max(-0.05, min(0.05, drift + self._rng.gauss(0.0, vol)))
            open_p = prev.close
            close_p = max(1.0, open_p * (1.0 + ret))
            high_p = max(open_p, close_p) * (1.0 + abs(self._rng.gauss(0.0, vol * 0.4)))
            low_p = max(0.5, min(open_p, close_p) * (1.0 - abs(self._rng.gauss(0.0, vol * 0.4))))
            ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            bar = Bar(
                timestamp=ts,
                symbol=self.symbol,
                open=round(open_p, 4),
                high=round(high_p, 4),
                low=round(low_p, 4),
                close=round(close_p, 4),
                volume=round(1000.0 * self._rng.uniform(0.8, 1.4), 2),
            )
            self._bars.append(bar)
            self._cursor += 1

        self.last_tick_epoch = time.time()
        return bar
