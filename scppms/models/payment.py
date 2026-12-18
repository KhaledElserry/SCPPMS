from __future__ import annotations

import uuid
from datetime import datetime

from ..enums import PaymentStatus


class Payment:
    def __init__(self, payment_id: str | None, amount: float, purpose: str, reference_id: str):
        self.payment_id = payment_id or str(uuid.uuid4())
        self.amount = amount
        self.purpose = purpose  # "PERMIT" or "CITATION"
        self.reference_id = reference_id  # permit_id or citation_id
        self.status = PaymentStatus.PENDING
        self.gateway_ref: str | None = None
        self.paid_at: datetime | None = None

    def confirm(self, gateway_ref: str, at: datetime) -> None:
        self.status = PaymentStatus.SUCCESS
        self.gateway_ref = gateway_ref
        self.paid_at = at

    def fail(self) -> None:
        self.status = PaymentStatus.FAILED

    def refund(self) -> None:
        self.status = PaymentStatus.REFUNDED

    def __repr__(self) -> str:  # pragma: no cover
        return f"Payment({self.payment_id!r}, {self.amount}, {self.status.value})"
