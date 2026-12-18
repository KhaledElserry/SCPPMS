from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .permit import Permit
    from .citation import Citation


class Vehicle:
    """One vehicle per user (BR-01): owner_id links back to a single User."""

    def __init__(self, plate_number: str, owner_id: str, make: str = "", model: str = "", color: str = ""):
        self.plate_number = plate_number
        self.owner_id = owner_id
        self.make = make
        self.model = model
        self.color = color
        self._permits: list["Permit"] = []
        self._citations: list["Citation"] = []

    # ---- relationships (kept private, exposed via methods) ----
    def add_permit(self, permit: "Permit") -> None:
        self._permits.append(permit)

    def add_citation(self, citation: "Citation") -> None:
        self._citations.append(citation)

    @property
    def permits(self) -> list["Permit"]:
        return list(self._permits)

    @property
    def citations(self) -> list["Citation"]:
        return list(self._citations)

    def get_active_permit(self) -> "Permit | None":
        from ..enums import PermitStatus
        for p in self._permits:
            if p.status == PermitStatus.ACTIVE:
                return p
        return None

    def get_pending_permit(self) -> "Permit | None":
        from ..enums import PermitStatus
        for p in self._permits:
            if p.status == PermitStatus.PENDING_PAYMENT:
                return p
        return None

    def count_overdue_citations(self) -> int:
        from ..enums import CitationStatus
        return sum(1 for c in self._citations if c.status == CitationStatus.OVERDUE)

    def is_tow_eligible(self) -> bool:
        """BR-12: 3 or more Overdue citations."""
        return self.count_overdue_citations() >= 3

    def __repr__(self) -> str:  # pragma: no cover
        return f"Vehicle({self.plate_number!r}, owner={self.owner_id!r})"
