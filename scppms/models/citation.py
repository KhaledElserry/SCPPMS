"""
Citation state machine (STD2):

    ISSUED --submitAppeal (<=14 days)-----> UNDER_APPEAL
    ISSUED --paymentConfirmed-------------> PAID
    ISSUED --due date passed---------------> OVERDUE
    UNDER_APPEAL --decide(UPHELD)----------> ISSUED (due = today + 7)
    UNDER_APPEAL --decide(DISMISSED)-------> DISMISSED
    OVERDUE --paymentConfirmed-------------> PAID
"""
from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta

from ..enums import FINE_AMOUNTS, CitationStatus, ViolationCode
from .permit import InvalidTransition

APPEAL_WINDOW_DAYS = 14  # BR-10
POST_APPEAL_PAYMENT_DAYS = 7  # BR-11


class Citation:
    def __init__(self, citation_id: str | None, plate_number: str,
                 violation_code: ViolationCode, issued_at: datetime,
                 gps_location: str, photo_urls: list[str], officer_id: str):
        if not photo_urls:
            raise ValueError("At least one photo is required (UC-03 step 4a)")
        self.citation_id = citation_id or str(uuid.uuid4())
        self.plate_number = plate_number
        self.violation_code = violation_code
        self.fine_amount = FINE_AMOUNTS[violation_code]
        self.issued_at = issued_at
        self.gps_location = gps_location
        self.photo_urls = list(photo_urls)
        self.officer_id = officer_id
        self.due_date: date = (issued_at + timedelta(days=APPEAL_WINDOW_DAYS)).date()
        self._status = CitationStatus.ISSUED
        self.payment_id: str | None = None
        self._paused_deadline = False

    @property
    def status(self) -> CitationStatus:
        return self._status

    def can_appeal(self, now: datetime) -> bool:
        return (
            self._status == CitationStatus.ISSUED
            and now <= self.issued_at + timedelta(days=APPEAL_WINDOW_DAYS)
        )

    def open_appeal(self, now: datetime) -> None:
        if not self.can_appeal(now):
            from ..exceptions import AppealWindowClosed
            raise AppealWindowClosed("Appeal window closed (more than 14 days since issue)")
        self._status = CitationStatus.UNDER_APPEAL
        self._paused_deadline = True

    def apply_decision(self, upheld: bool, now: datetime) -> None:
        if self._status != CitationStatus.UNDER_APPEAL:
            raise InvalidTransition("Only a citation Under Appeal can receive a decision")
        if upheld:
            self._status = CitationStatus.ISSUED
            self.due_date = (now + timedelta(days=POST_APPEAL_PAYMENT_DAYS)).date()
        else:
            self._status = CitationStatus.DISMISSED

    def mark_paid(self, payment_id: str) -> None:
        if self._status not in (CitationStatus.ISSUED, CitationStatus.OVERDUE):
            raise InvalidTransition(f"Cannot pay a citation in state {self._status}")
        self._status = CitationStatus.PAID
        self.payment_id = payment_id

    def mark_overdue_if_due(self, now: datetime) -> bool:
        """BR-10: returns True if this call transitioned it to Overdue."""
        if self._status == CitationStatus.ISSUED and now.date() > self.due_date:
            self._status = CitationStatus.OVERDUE
            return True
        return False

    def __repr__(self) -> str:  # pragma: no cover
        return f"Citation({self.citation_id[:8]}, {self.violation_code.value}, {self._status.value})"
