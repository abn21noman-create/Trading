"""Simulated and historical OHLCV market data provider (Paper-Trading Only).

NOTE: In v1, all market data is deterministic historical/simulated data so users
can safely test strategies, fees, slippage, walk-forward validation, and risk
controls without connecting a live broker or exchange.
"""

from __future__ import annotations

import csv
import math
import random
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from app.models import Bar, SymbolId


DATA_DIR = Path(__file__).resolve().parent.parent / "data"
SAMPLE_CSV_PATH = DATA_DIR / "sample_ohlcv.csv"

SYMBOL_CATALOG: list[dict[str, str]] = [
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

_SYMBOL_SPECS: dict[str, dict[str, float | int]] = {
    "SIM-IDX": {"seed": 101, "start": 100.0, "base_vol": 0.0085, "drift": 0.00025, "cycle_amp": 0.0018},
    "SIM-TECH": {"seed": 202, "start": 250.0, "base_vol": 0.0145, "drift": 0.00035, "cycle_amp": 0.0030},
    "SIM-GOLD": {"seed": 303, "start": 1800.0, "base_vol": 0.0055, "drift": 0.00012, "cycle_amp": 0.0014},
}


def generate_historical_bars(symbol: SymbolId = "SIM-IDX", count: int = 640) -> list[Bar]:
    """Generate deterministic multi-regime OHLCV bars (bull, sideways, crash, recovery).

    Deterministic seeding guarantees reproducible backtests and walk-forward audits.
    """
    spec = _SYMBOL_SPECS.get(symbol, _SYMBOL_SPECS["SIM-IDX"])
    rng = random.Random(int(spec["seed"]))
    price = float(spec["start"])
    base_vol = float(spec["base_vol"])
    base_drift = float(spec["drift"])
    cycle_amp = float(spec["cycle_amp"])

    start_dt = datetime(2025, 1, 1, 0, 0, tzinfo=timezone.utc)
    bars: list[Bar] = []

    for i in range(count):
        # Multi-regime shifts so strategies are tested across uptrend, chop, drawdown & rebound
        phase = i % 240
        if phase < 85:
            regime_drift = base_drift * 2.2
            regime_vol = base_vol * 0.9
        elif phase < 140:
            regime_drift = 0.0
            regime_vol = base_vol * 0.75
        elif phase < 185:
            # Drawdown / stress regime to verify risk engine & max-drawdown kill switch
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
    """Create sample_ohlcv.csv if not present so users can inspect historical CSV data."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if not SAMPLE_CSV_PATH.exists():
        bars = generate_historical_bars("SIM-IDX", count=640)
        with SAMPLE_CSV_PATH.open("w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(["timestamp", "symbol", "open", "high", "low", "close", "volume"])
            for b in bars:
                writer.writerow([b.timestamp, b.symbol, b.open, b.high, b.low, b.close, b.volume])
    return SAMPLE_CSV_PATH


def load_historical_bars(symbol: SymbolId = "SIM-IDX") -> list[Bar]:
    """Load historical bars for a symbol (CSV-backed for SIM-IDX, deterministic for others)."""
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
    """Streams simulated market bars one tick at a time for paper trading.

    Includes explicit fault-injection hooks (stale data, API error) so operators can
    safely drill and verify the Risk Engine's auto-stop behavior.
    """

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
        self._rng = random.Random(int(_SYMBOL_SPECS[self.symbol]["seed"]) + 500)
        self.last_tick_epoch = time.time()
        self._pending_api_errors = 0

    def history(self) -> list[Bar]:
        """Returns all bars revealed so far (strictly no future look-ahead)."""
        return self._bars[: self._cursor]

    def current_bar(self) -> Bar:
        return self._bars[self._cursor - 1]

    def inject_stale_data(self, stale_seconds: float = 120.0) -> None:
        """Simulates a frozen/stale market feed to verify Risk Engine auto-stop."""
        self.last_tick_epoch = time.time() - stale_seconds

    def inject_api_errors(self, count: int = 3) -> None:
        """Queues simulated market-data API errors to verify error-threshold auto-stop."""
        self._pending_api_errors += count

    def next_bar(self) -> Bar:
        """Advance feed by 1 simulated bar or raise RuntimeError if API fault injected."""
        if self._pending_api_errors > 0:
            self._pending_api_errors -= 1
            raise RuntimeError("সিমুলেটেড মার্কেট-ডেটা API সংযোগ ব্যর্থতা (Fault Drill)")

        if self._cursor < len(self._bars):
            bar = self._bars[self._cursor]
            self._cursor += 1
        else:
            # Continue seamlessly past historical window with realistic synthetic continuation
            prev = self._bars[-1]
            spec = _SYMBOL_SPECS[self.symbol]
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
