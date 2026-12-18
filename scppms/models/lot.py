from __future__ import annotations


class ParkingLot:
    """FR5/BR-13: live occupancy = entries - exits; Full once at capacity."""

    def __init__(self, lot_id: str, name: str, capacity: int, zone_id: str):
        self.lot_id = lot_id
        self.name = name
        self.capacity = capacity
        self.zone_id = zone_id
        self._entries = 0
        self._exits = 0
        self._gates: list = []

    def add_gate(self, gate) -> None:
        self._gates.append(gate)

    @property
    def gates(self) -> list:
        return list(self._gates)

    def get_occupancy(self) -> int:
        return self._entries - self._exits

    def get_free_spaces(self) -> int:
        return max(0, self.capacity - self.get_occupancy())

    def is_full(self) -> bool:
        return self.get_occupancy() >= self.capacity

    def record_entry(self) -> None:
        self._entries += 1

    def record_exit(self) -> None:
        """A car leaving an empty lot (e.g. it was let in by a manual
        override that was not counted) must not push occupancy below 0."""
        if self.get_occupancy() > 0:
            self._exits += 1

    def __repr__(self) -> str:  # pragma: no cover
        return f"ParkingLot({self.lot_id!r}, {self.get_occupancy()}/{self.capacity})"
