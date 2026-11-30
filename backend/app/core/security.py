"""Default workspace user helper and sliding-window rate limiting."""

from __future__ import annotations

import time
from collections import defaultdict, deque
from threading import Lock

from fastapi import Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.models.user import User

DEFAULT_WORKSPACE_EMAIL = "workspace@divyadrishti.local"
DEFAULT_WORKSPACE_NAME = "Divya Drishti"


def get_workspace_user(db: Session = Depends(get_db)) -> User:
    """Return the active workspace user without requiring sign-in."""

    user = db.scalar(select(User).order_by(User.id.asc()).limit(1))
    if user is not None:
        return user

    user = User(
        name=DEFAULT_WORKSPACE_NAME,
        email=DEFAULT_WORKSPACE_EMAIL,
        password_hash="disabled",
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


class SlidingWindowRateLimiter:
    """In-process rate limiter. Good enough for a single-instance MVP."""

    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = Lock()
        self._last_cleanup = 0.0

    def allow(self, key: str, limit: int, window_seconds: int = 60) -> bool:
        now = time.monotonic()
        with self._lock:
            bucket = self._hits[key]
            cutoff = now - window_seconds
            while bucket and bucket[0] < cutoff:
                bucket.popleft()
            if len(bucket) >= limit:
                return False
            bucket.append(now)
            if now - self._last_cleanup > 300:
                self._last_cleanup = now
                for bucket_key in [k for k, v in self._hits.items() if not v or v[-1] < cutoff]:
                    self._hits.pop(bucket_key, None)
            return True

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


rate_limiter = SlidingWindowRateLimiter()


def rate_limit(scope: str, limit: int | None = None, window_seconds: int = 60):
    """Dependency factory enforcing a per-IP sliding window limit."""

    cap = limit or settings.rate_limit_per_minute

    def _dependency(request: Request) -> None:
        client = request.client.host if request.client else "unknown"
        if not rate_limiter.allow(f"{scope}:{client}", cap, window_seconds):
            raise HTTPException(status_code=429, detail="Too many requests, please slow down")

    return _dependency
