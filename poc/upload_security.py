"""Best-effort in-memory throttling for the shared Streamlit upload password."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable


class PasswordAttemptLimiter:
    def __init__(
        self,
        max_attempts: int = 5,
        window_seconds: int = 15 * 60,
        clock: Callable[[], float] = time.monotonic,
    ):
        self.max_attempts = max_attempts
        self.window_seconds = window_seconds
        self.clock = clock
        self._attempts: dict[str, list[float]] = {}
        self._locked_until: dict[str, float] = {}
        self._lock = threading.Lock()

    def _recent_attempts(self, now: float) -> None:
        cutoff = now - self.window_seconds
        for key, attempts in list(self._attempts.items()):
            recent = [attempt for attempt in attempts if attempt > cutoff]
            if recent:
                self._attempts[key] = recent
            else:
                self._attempts.pop(key, None)
        for key, locked_until in list(self._locked_until.items()):
            if locked_until <= now:
                self._locked_until.pop(key, None)

    def lock_seconds(self, key: str) -> int:
        now = self.clock()
        with self._lock:
            self._recent_attempts(now)
            locked_until = self._locked_until.get(key, now)
            return max(0, int(locked_until - now + 0.999))

    def record_failure(self, key: str) -> int:
        now = self.clock()
        with self._lock:
            self._recent_attempts(now)
            if self._locked_until.get(key, 0) > now:
                return 0
            attempts = self._attempts.setdefault(key, [])
            attempts.append(now)
            remaining = self.max_attempts - len(attempts)
            if remaining <= 0:
                self._locked_until[key] = now + self.window_seconds
                return 0
            return remaining

    def clear(self, key: str) -> None:
        with self._lock:
            self._attempts.pop(key, None)
            self._locked_until.pop(key, None)
