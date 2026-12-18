"""
Permit state machine (STD1):

    PENDING_PAYMENT --paymentConfirmed--> ACTIVE
    PENDING_PAYMENT --timeout/failed-----> CANCELLED
    ACTIVE --renew (last 14 days)--------> ACTIVE (new end date)
    ACTIVE --cancel()---------------------> CANCELLED
    ACTIVE --3+ overdue citations--------> SUSPENDED
    ACTIVE --end date + grace passed-----> EXPIRED
    SUSPENDED --all fines paid------------> ACTIVE
    SUSPENDED --end date passed-----------> EXPIRED

The class itself enforces these transitions: it never trusts a caller to
set `.status` directly from the outside (that attribute is private).
"""
from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta

from ..enums import PermitStatus, PermitType
from ..exceptions import DomainError


class InvalidTransition(DomainError):
    pass


RENEWAL_WINDOW_DAYS = 14  # BR-05
GRACE_PERIOD_MINUTES = 15  # BR-07
PAYMENT_TIMEOUT_HOURS = 48  # BR-04


class Permit:
    def __init__(self, permit_id: str | None, user_id: str, plate_number: str,
                 permit_type: PermitType, zone_id: str,
                 start_date: date, end_date: date, requested_at: datetime,
                 price: float):
        self.permit_id = permit_id or str(uuid.uuid4())
        self.user_id = user_id
        self.plate_number = plate_number
        self.type = permit_type
        self.zone_id = zone_id
        self.start_date = start_date
        self.end_date = end_date
        self.requested_at = requested_at
        self.price = price
        self._status = PermitStatus.PENDING_PAYMENT
        self.payment_id: str | None = None

    @property
    def status(self) -> PermitStatus:
        return self._status

    # ---- transitions ----
    def activate(self) -> None:
        if self._status != PermitStatus.PENDING_PAYMENT:
            raise InvalidTransition(f"Cannot activate a permit in state {self._status}")
        self._status = PermitStatus.ACTIVE

    def cancel(self) -> None:
        if self._status not in (PermitStatus.PENDING_PAYMENT, PermitStatus.ACTIVE):
            raise InvalidTransition(f"Cannot cancel a permit in state {self._status}")
        self._status = PermitStatus.CANCELLED

    def suspend(self) -> None:
        if self._status != PermitStatus.ACTIVE:
            return
        self._status = PermitStatus.SUSPENDED

    def restore(self) -> None:
        """allFinesPaid: SUSPENDED -> ACTIVE (if not expired)."""
        if self._status != PermitStatus.SUSPENDED:
            return
        self._status = PermitStatus.ACTIVE

    def expire(self) -> None:
        if self._status in (PermitStatus.ACTIVE, PermitStatus.SUSPENDED):
            self._status = PermitStatus.EXPIRED

    def days_left(self, now: datetime) -> int:
        return (self.end_date - now.date()).days

    def check_renewable(self, now: datetime) -> None:
        """BR-05: renewable only while Active and in the last 14 days.
        Raises instead of returning a flag so callers can validate *before*
        charging money."""
        if self._status != PermitStatus.ACTIVE:
            raise InvalidTransition("Only an Active permit can be renewed")
        if self.days_left(now) > RENEWAL_WINDOW_DAYS:
            from ..exceptions import RenewalWindowClosed
            raise RenewalWindowClosed(
                f"Permit can only be renewed in its last {RENEWAL_WINDOW_DAYS} days "
                f"({self.days_left(now)} days remain)"
            )

    def renew(self, new_end_date: date, now: datetime) -> None:
        self.check_renewable(now)
        if new_end_date <= self.end_date:
            raise InvalidTransition("New end date must be after the current end date")
        self.end_date = new_end_date

    # ---- queries ----
    def is_pending_timed_out(self, now: datetime) -> bool:
        """BR-04: unpaid requests are cancelled after 48 hours."""
        return (
            self._status == PermitStatus.PENDING_PAYMENT
            and now >= self.requested_at + timedelta(hours=PAYMENT_TIMEOUT_HOURS)
        )

    def is_past_grace(self, now: datetime) -> bool:
        grace_end = datetime.combine(self.end_date, datetime.min.time()) + timedelta(
            days=1, minutes=GRACE_PERIOD_MINUTES
        )
        return now >= grace_end

    def is_valid_for(self, zone_id: str, now: datetime) -> bool:
        """FR7: Active, correct zone, and not past its end date."""
        return (
            self._status == PermitStatus.ACTIVE
            and self.zone_id == zone_id
            and now.date() <= self.end_date
        )

    def __repr__(self) -> str:  # pragma: no cover
        return f"Permit({self.permit_id[:8]}, {self.type.value}, {self._status.value})"
