from __future__ import annotations

from ..enums import GateDirection


class Gate:
    """Represents one physical gate. The real ALPR/controller hardware is
    simulated (see scppms.external) -- this class only models the gate's
    own state: whether it is online and its offline permit cache (NFR5)."""

    def __init__(self, gate_id: str, lot_id: str, direction: GateDirection):
        self.gate_id = gate_id
        self.lot_id = lot_id
        self.direction = direction
        self.online = True
        self.cached_plates: set[str] = set()
        self.is_open = False             # barrier state (simulated hardware)
        self.last_reason = ""            # why the barrier last stayed closed

    def open(self) -> None:
        self.is_open = True
        self.last_reason = ""

    def keep_closed(self, reason: str) -> None:
        self.is_open = False
        self.last_reason = reason

    def refresh_cache(self, plates: list[str]) -> None:
        self.cached_plates = set(plates)

    def __repr__(self) -> str:  # pragma: no cover
        return f"Gate({self.gate_id!r}, {self.direction.value}, online={self.online})"
