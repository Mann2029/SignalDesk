"""Centralized configuration, structured logging, and thread-safe TTL caching."""

import logging
import os
import threading
import time
from typing import Generic, TypeVar

T = TypeVar("T")

LOG_FORMAT = "%(asctime)s | %(levelname)s | %(name)s | %(message)s"


def _env_float(name: str, default: float) -> float:
    """Safely parse a positive float environment variable with fallback."""
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        value = float(raw)
        return value if value > 0 else default
    except ValueError:
        return default


def get_logger(name: str) -> logging.Logger:
    """Return a consistently formatted module logger."""
    root = logging.getLogger()
    if not root.handlers:
        logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO").upper(), format=LOG_FORMAT)
    return logging.getLogger(name)


HTTP_HEADERS: dict[str, str] = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9",
}

LIVE_INDICES: tuple[tuple[str, str], ...] = (
    ("^NSEI", "NIFTY 50"),
    ("^BSESN", "SENSEX"),
    ("^NSEBANK", "BANK NIFTY"),
)

LIVE_WATCHLIST: tuple[str, ...] = (
    "HDFCBANK.NS",
    "RELIANCE.NS",
    "TCS.NS",
    "INFY.NS",
    "ICICIBANK.NS",
    "BHARTIARTL.NS",
    "ITC.NS",
    "SBIN.NS",
)

PEER_SECTORS: dict[str, str] = {
    "HDFCBANK.NS": "Financial Services",
    "ICICIBANK.NS": "Financial Services",
    "SBIN.NS": "Financial Services",
    "RELIANCE.NS": "Energy",
    "TCS.NS": "Technology",
    "INFY.NS": "Technology",
    "BHARTIARTL.NS": "Communication Services",
    "ITC.NS": "Consumer Defensive",
}

RATE_SENSITIVE_SECTORS: frozenset[str] = frozenset({
    "Financial Services",
    "Banking",
    "Real Estate",
    "Consumer Cyclical",
    "Auto",
})

MODEL_PRICING_USD_PER_M: dict[str, tuple[float, float]] = {
    "openai/gpt-oss-20b": (0.17, 0.36),
    "openai/gpt-oss-120b": (0.33, 0.71),
    "qwen/qwen3.8-27b": (0.80, 4.00),
}

USD_TO_INR: float = _env_float("USD_TO_INR", 85.0)
MAX_UPLOAD_BYTES: int = 2 * 1024 * 1024  # 2 MB limit for uploaded filings
ALLOWED_UPLOAD_EXTENSIONS: frozenset[str] = frozenset({".pdf", ".txt"})
MAX_SHOCK_TEXT_CHARS: int = 4000
MAX_URL_RESPONSE_BYTES: int = 1_500_000


class TTLCache(Generic[T]):
    """Bounded, thread-safe in-memory TTL cache with stale-entry pruning."""

    def __init__(self, ttl_seconds: float, max_entries: int = 64) -> None:
        if ttl_seconds <= 0 or max_entries < 1:
            raise ValueError("ttl_seconds must be > 0 and max_entries must be >= 1.")
        self._ttl = ttl_seconds
        self._max_entries = max_entries
        self._lock = threading.Lock()
        self._store: dict[str, tuple[float, T]] = {}

    def get(self, key: str) -> T | None:
        """Retrieve a non-expired value by key, or None if missing/expired."""
        now = time.monotonic()
        with self._lock:
            entry = self._store.get(key)
            if entry is None:
                return None
            ts, value = entry
            if (now - ts) > self._ttl:
                self._store.pop(key, None)
                return None
            return value

    def set(self, key: str, value: T) -> None:
        """Store a value, pruning expired entries before evicting the oldest active entry."""
        now = time.monotonic()
        with self._lock:
            expired = [k for k, (ts, _) in self._store.items() if (now - ts) > self._ttl]
            for k in expired:
                self._store.pop(k, None)

            if key not in self._store and len(self._store) >= self._max_entries:
                oldest_key = min(self._store, key=lambda k: self._store[k][0])
                self._store.pop(oldest_key, None)

            self._store[key] = (now, value)

    def clear(self) -> None:
        """Remove all entries from the cache."""
        with self._lock:
            self._store.clear()

    def size(self) -> int:
        """Return the current number of cached entries."""
        with self._lock:
            return len(self._store)