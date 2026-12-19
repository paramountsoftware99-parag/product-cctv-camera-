"""Simple in-process sliding-window rate limiter. For multi-instance deployments put a
shared limiter (e.g. Redis or the reverse proxy) in front; this still protects a single node."""
import threading
import time
from collections import defaultdict, deque

from fastapi import HTTPException, Request

_lock = threading.Lock()
_hits: dict[str, deque] = defaultdict(deque)


def check(key: str, limit: int, window: float) -> None:
    now = time.monotonic()
    with _lock:
        q = _hits[key]
        while q and now - q[0] > window:
            q.popleft()
        if len(q) >= limit:
            raise HTTPException(429, "Too many requests. Please wait a moment and try again.")
        q.append(now)


def limit(name: str, limit_: int, window: float):
    def dep(request: Request):
        ip = request.client.host if request.client else "?"
        check(f"{name}:{ip}", limit_, window)
    return dep


def reset():
    with _lock:
        _hits.clear()
