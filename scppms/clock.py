"""
Clock abstraction (Dependency Inversion Principle).

Almost every business rule in the SRS is time-based: the 48-hour payment
timeout (BR-04), the 14-day renewal/appeal window (BR-05, BR-10), the
7-day post-appeal payment window (BR-11), the 15-minute grace period
(BR-07) and the 30-second QR refresh (BR-06/FR4). If the rest of the
code called datetime.now() directly, none of these rules could be
tested without actually waiting. Instead every controller takes a
Clock, and tests inject a FakeClock they can fast-forward.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import datetime, timedelta


class Clock(ABC):
    """Abstract source of "now". Depend on this, never on datetime.now()."""

    @abstractmethod
    def now(self) -> datetime:
        raise NotImplementedError


class SystemClock(Clock):
    """Real wall-clock time, used by the CLI / production app."""

    def now(self) -> datetime:
        return datetime.now()


class FakeClock(Clock):
    """Controllable clock used by tests (and demo scripts)."""

    def __init__(self, start: datetime | None = None):
        self._now = start or datetime(2026, 1, 1, 8, 0, 0)

    def now(self) -> datetime:
        return self._now

    def advance(self, **kwargs) -> None:
        """advance(hours=48) / advance(days=14) / advance(seconds=31) ..."""
        self._now += timedelta(**kwargs)

    def set(self, dt: datetime) -> None:
        self._now = dt


class OffsetClock(Clock):
    """Real time plus a movable offset: used by the CLI in demo mode
    (SCPPMS_DEMO=1) so a human tester can "skip ahead 48 hours" and watch
    the time-based business rules fire without waiting."""

    def __init__(self):
        self._offset = timedelta(0)

    def now(self) -> datetime:
        return datetime.now() + self._offset

    def advance(self, **kwargs) -> None:
        self._offset += timedelta(**kwargs)
