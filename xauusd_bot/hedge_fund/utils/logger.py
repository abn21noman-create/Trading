"""সহজ, রঙিন লগার — পুরো সিস্টেম এটাই ব্যবহার করে।"""
import logging
import sys

# Ensure stdout/stderr use UTF-8 so emoji and Unicode console output do not crash
for stream_name in ("stdout", "stderr"):
    stream = getattr(sys, stream_name, None)
    if stream is not None:
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

_FMT = "%(asctime)s | %(levelname)-7s | %(name)-14s | %(message)s"
_DATEFMT = "%H:%M:%S"


def get_logger(name: str = "hf") -> logging.Logger:
    logger = logging.getLogger(name)
    if logger.handlers:
        return logger
    logger.setLevel(logging.INFO)
    h = logging.StreamHandler(sys.stdout)
    h.setFormatter(logging.Formatter(_FMT, datefmt=_DATEFMT))
    logger.addHandler(h)
    logger.propagate = False
    return logger
