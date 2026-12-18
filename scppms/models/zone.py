from __future__ import annotations

from typing import TYPE_CHECKING

from ..enums import UserType

if TYPE_CHECKING:
    from .permit import Permit


class Zone:
    """Groups one or more ParkingLots for one user type (BR-03)."""

    def __init__(self, zone_id: str, name: str, allowed_type: UserType):
        self.zone_id = zone_id
        self.name = name
        self.allowed_type = allowed_type
        self._lots: list = []

    def add_lot(self, lot) -> None:
        self._lots.append(lot)

    @property
    def lots(self) -> list:
        return list(self._lots)

    def allows(self, permit: "Permit") -> bool:
        """BR-03: a permit is valid only in the zone(s) it was issued for."""
        return permit.zone_id == self.zone_id

    def total_free_spaces(self) -> int:
        return sum(lot.get_free_spaces() for lot in self._lots)

    def __repr__(self) -> str:  # pragma: no cover
        return f"Zone({self.zone_id!r}, {self.name!r})"
