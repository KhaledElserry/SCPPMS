from __future__ import annotations

import uuid
from datetime import datetime

from ..enums import EventType


class AccessEvent:
    """Audit log entry for every gate decision (NFR7: not editable)."""

    def __init__(self, event_id: str | None, gate_id: str, credential: str,
                 time: datetime, event_type: EventType, granted: bool, reason: str = ""):
        self.event_id = event_id or str(uuid.uuid4())
        self.gate_id = gate_id
        self.credential = credential
        self.time = time
        self.type = event_type
        self.granted = granted
        self.reason = reason

    def get_summary(self) -> str:
        outcome = "GRANTED" if self.granted else f"DENIED ({self.reason})"
        return f"[{self.time:%Y-%m-%d %H:%M:%S}] {self.type.value} at {self.gate_id} for {self.credential}: {outcome}"

    def __repr__(self) -> str:  # pragma: no cover
        return f"AccessEvent({self.get_summary()})"
