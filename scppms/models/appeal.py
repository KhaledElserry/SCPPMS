from __future__ import annotations

import uuid
from datetime import datetime

from ..enums import AppealDecision


class Appeal:
    """Composition: owned by exactly one Citation (Citation <>- Appeal)."""

    def __init__(self, appeal_id: str | None, citation_id: str, reason: str, submitted_at: datetime):
        self.appeal_id = appeal_id or str(uuid.uuid4())
        self.citation_id = citation_id
        self.reason = reason
        self.submitted_at = submitted_at
        self.decision = AppealDecision.PENDING
        self.decided_at: datetime | None = None
        self.decided_by: str | None = None

    def is_open(self) -> bool:
        return self.decision == AppealDecision.PENDING

    def decide(self, decision: AppealDecision, by_admin_id: str, now: datetime) -> None:
        if not self.is_open():
            from ..exceptions import AppealAlreadyDecided
            raise AppealAlreadyDecided("This appeal has already been decided")
        if decision == AppealDecision.PENDING:
            raise ValueError("decision must be UPHELD or DISMISSED")
        self.decision = decision
        self.decided_by = by_admin_id
        self.decided_at = now

    def __repr__(self) -> str:  # pragma: no cover
        return f"Appeal({self.appeal_id[:8]}, {self.decision.value})"
