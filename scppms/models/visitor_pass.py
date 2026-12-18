"""
VisitorPass state machine (STD3):

    REQUESTED --under daily limit----> APPROVED
    REQUESTED --limit reached--------> REJECTED
    APPROVED --qrValidated------------> USED
    APPROVED --visit date passed------> EXPIRED
    APPROVED --cancel() by host-------> CANCELLED
"""
from __future__ import annotations

import hashlib
import hmac
import uuid
from datetime import date, datetime

from ..enums import PassStatus

QR_WINDOW_SECONDS = 30  # FR4/FR11


class VisitorPass:
    def __init__(self, pass_id: str | None, host_id: str, visitor_name: str,
                 visitor_phone: str, plate: str, visit_date: date, secret_key: str | None = None):
        self.pass_id = pass_id or str(uuid.uuid4())
        self.host_id = host_id
        self.visitor_name = visitor_name
        self.visitor_phone = visitor_phone
        self.plate = plate
        self.visit_date = visit_date
        self.secret_key = secret_key or uuid.uuid4().hex
        self._status = PassStatus.REQUESTED

    @property
    def status(self) -> PassStatus:
        return self._status

    def approve(self) -> None:
        self._status = PassStatus.APPROVED

    def reject(self) -> None:
        self._status = PassStatus.REJECTED

    def cancel(self) -> None:
        if self._status != PassStatus.APPROVED:
            return
        self._status = PassStatus.CANCELLED

    def is_expired(self, now: datetime) -> bool:
        return now.date() > self.visit_date

    def mark_used(self) -> None:
        self._status = PassStatus.USED

    def mark_expired_if_due(self, now: datetime) -> bool:
        if self._status == PassStatus.APPROVED and self.is_expired(now):
            self._status = PassStatus.EXPIRED
            return True
        return False

    # ---- dynamic QR (FR4): HMAC-signed token that changes every 30s ----
    def generate_qr(self, now: datetime) -> str:
        bucket = int(now.timestamp()) // QR_WINDOW_SECONDS
        msg = f"{self.pass_id}:{bucket}".encode()
        sig = hmac.new(self.secret_key.encode(), msg, hashlib.sha256).hexdigest()[:16]
        return f"{self.pass_id}.{bucket}.{sig}"

    def validate_qr(self, token: str, now: datetime) -> bool:
        """FR11: check signature, 30-second window, visit date, and status."""
        try:
            pass_id, bucket_str, sig = token.split(".")
            bucket = int(bucket_str)
        except (ValueError, AttributeError):
            return False
        if pass_id != self.pass_id:
            return False
        if self._status != PassStatus.APPROVED:
            return False
        if self.is_expired(now):
            return False
        current_bucket = int(now.timestamp()) // QR_WINDOW_SECONDS
        if bucket != current_bucket:
            return False
        expected_msg = f"{self.pass_id}:{bucket}".encode()
        expected_sig = hmac.new(self.secret_key.encode(), expected_msg, hashlib.sha256).hexdigest()[:16]
        return hmac.compare_digest(sig, expected_sig)

    def __repr__(self) -> str:  # pragma: no cover
        return f"VisitorPass({self.pass_id[:8]}, {self._status.value})"
