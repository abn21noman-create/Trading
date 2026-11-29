"""Standalone Background Worker Entrypoint (Paper-Trading Only).

Why this file exists:
Vercel is designed for serverless/static frontend hosting and is NOT suitable for
continuous long-running trading loops. Deploy this worker separately on a dedicated
background-worker host (e.g., Railway, Render Background Worker, Fly.io, or a VPS)
sharing the same PostgreSQL/Supabase database with the API & Vercel dashboard.
"""

from __future__ import annotations

import asyncio
import logging
import signal
import sys

from app.config import PAPER_ONLY_BUILD, settings
from app.paper_engine import PaperTradingEngine

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | WORKER | %(message)s",
)
logger = logging.getLogger("paper_trading.worker")


async def run_worker() -> None:
    if not PAPER_ONLY_BUILD:
        logger.critical("Safety check failed: PAPER_ONLY_BUILD must be True in v1.")
        sys.exit(1)

    engine = PaperTradingEngine(settings=settings)
    engine.start()
    stop_event = asyncio.Event()

    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop_event.set)
        except NotImplementedError:
            pass

    logger.info(
        "Standalone Paper-Trading Worker started (mode=%s, symbol=%s, strategy=%s, interval=%.1fs)",
        settings.effective_mode(),
        engine.symbol,
        engine.active_strategy_id,
        engine.tick_interval_seconds,
    )

    try:
        await engine.background_loop(stop_event)
    finally:
        engine.pause()
        engine.db.close()
        logger.info("Standalone Paper-Trading Worker stopped cleanly.")


if __name__ == "__main__":
    asyncio.run(run_worker())
