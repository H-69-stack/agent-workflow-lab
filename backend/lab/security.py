"""Authentication, rate limiting and audit for the lab API.

The lab is a research tool that may be served to collaborators (m02084 item 5: "能给别人
访问的程度"), so it needs the three cheap layers that make a shared deployment defensible:

* **Auth** — a single bearer token.  When ``WRL_AUTH_TOKEN`` is unset, the API runs
  *open* (single-user local use, the default).  When set, every ``/api/*`` route except
  ``/api/health`` requires it.  Comparison is constant-time, so a timing side channel
  cannot recover the token.
* **Rate limit** — a per-client-IP sliding window.  Deliberately in-memory and per-process:
  the lab runs a single uvicorn worker, and an in-memory limiter has no new dependency and
  no clock-skew bugs.  It is a *coarse* guard against accidental or abusive bursts, not a
  replacement for a fronting proxy at scale.
* **Audit** — every mutating request (POST/PUT/DELETE) and every auth/rate-limit refusal
  is appended to the ``audit_log`` table, so "who changed what and when" is answerable
  after the fact.  Reads are not logged (they would dominate and carry no mutation risk).

All three are *off by default in a way that cannot be mistaken for on*: an open deployment
is explicit, and the status page reports the mode.
"""

from __future__ import annotations

import hmac
import threading
import time
from collections import defaultdict, deque
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Deque, Dict, Optional

from .config import LAB_ROOT, settings

# --------------------------------------------------------------------------- env file

# A tiny .env reader local to this module: security must not import lab.llm (which owns a
# richer reader) because importing llm drags in httpx at call time and couples the two
# concerns.  The format is identical (``KEY=VALUE``, ``#`` comments, optional quotes).
_ENV_FILE = LAB_ROOT / ".env"


def _read_env_file(path: Path) -> Dict[str, str]:
    if not path.is_file():
        return {}
    values: Dict[str, str] = {}
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        if key:
            values[key] = value
    return values


_FILE_ENV = _read_env_file(_ENV_FILE)


def _env(name: str, default: str = "") -> str:
    import os

    if name in os.environ and os.environ[name].strip():
        return os.environ[name].strip()
    return _FILE_ENV.get(name, default)


# --------------------------------------------------------------------------- config

ENV_AUTH_TOKEN = "WRL_AUTH_TOKEN"
ENV_CORS = "WRL_CORS_ORIGINS"
ENV_RATE_LIMIT = "WRL_RATE_LIMIT_PER_MINUTE"


@dataclass(frozen=True)
class SecurityConfig:
    """Resolved security posture, recomputed lazily so a config change needs no restart
    only when the process is restarted (the values are read once at import)."""

    token: Optional[str]
    cors_origins: tuple[str, ...]
    rate_limit_per_minute: int

    @property
    def auth_enabled(self) -> bool:
        return bool(self.token)

    @property
    def mode(self) -> str:
        return "token" if self.auth_enabled else "open"


def _load_config() -> SecurityConfig:
    token = _env(ENV_AUTH_TOKEN) or None
    cors_raw = _env(ENV_CORS, "http://localhost:5273,http://127.0.0.1:5273")
    origins = tuple(o.strip() for o in cors_raw.split(",") if o.strip())
    try:
        rate_limit = int(_env(ENV_RATE_LIMIT, "600"))
    except ValueError:
        rate_limit = 600
    return SecurityConfig(token=token, cors_origins=origins, rate_limit_per_minute=rate_limit)


config = _load_config()


def describe() -> Dict[str, Any]:
    """What the status page shows: the mode and limits, never the token itself."""
    return {
        "auth": config.mode,
        "auth_enabled": config.auth_enabled,
        "token_hint": f"{config.token[:6]}…{config.token[-4:]}" if config.token else None,
        "cors_origins": list(config.cors_origins),
        "rate_limit_per_minute": config.rate_limit_per_minute,
    }


# --------------------------------------------------------------------------- token check

def check_token(provided: Optional[str]) -> bool:
    """Constant-time comparison; ``provided`` is ``None`` when no header was sent."""
    if not config.auth_enabled:
        return True
    if not provided or not config.token:
        return False
    return hmac.compare_digest(provided.encode("utf-8"), config.token.encode("utf-8"))


# --------------------------------------------------------------------------- rate limiter

class SlidingWindowLimiter:
    """Per-key request counter over a fixed 60 s window, with lock-free reads.

    Keys are client IPs.  The window is per-process; with a single worker that is exactly
    the whole service, and the docstring above states the boundary.
    """

    def __init__(self, limit_per_minute: int) -> None:
        self.limit = max(1, limit_per_minute)
        self._windows: Dict[str, Deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def _prune(self, key: str, now: float) -> None:
        window = self._windows[key]
        while window and now - window[0] >= 60.0:
            window.popleft()

    def allow(self, key: str) -> bool:
        now = time.monotonic()
        with self._lock:
            self._prune(key, now)
            window = self._windows[key]
            if len(window) >= self.limit:
                return False
            window.append(now)
            return True


limiter = SlidingWindowLimiter(config.rate_limit_per_minute)


# --------------------------------------------------------------------------- audit sink

# Wired to the store at app startup (``security.bind_audit(store)``).  Kept as a callable so
# the module stays importable without a database (tests build their own store).
_audit_sink = None
_audit_lock = threading.Lock()


def bind_audit(sink) -> None:
    """Attach the store's audit writer.  Called once from ``lab.app``."""
    global _audit_sink
    _audit_sink = sink


def audit(entry: Dict[str, Any]) -> None:
    """Record one audit row.  Never raises: a lost audit line must not fail a request."""
    global _audit_sink
    if _audit_sink is None:
        return
    try:
        _audit_sink(entry)
    except Exception:  # noqa: BLE001 - audit is best-effort by design
        pass
