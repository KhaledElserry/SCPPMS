"""
In-memory repository (Single Responsibility: controllers do business
logic, Store only holds and looks up objects). The SQLite persistence
layer (persistence.py) loads into / dumps out of exactly this Store,
so controllers never need to know whether data lives in memory or in
a database.
"""
from __future__ import annotations

from .models import (
    Appeal, Citation, Gate, ParkingLot, Payment, Permit, User, Vehicle,
    VisitorPass, Zone, AccessEvent,
)
from .external import FakeIdentityProvider


class Store:
    def __init__(self):
        self.identity = FakeIdentityProvider()
        self.vehicles: dict[str, Vehicle] = {}          # plate -> Vehicle
        self.permits: dict[str, Permit] = {}             # permit_id -> Permit
        self.payments: dict[str, Payment] = {}           # payment_id -> Payment
        self.zones: dict[str, Zone] = {}                 # zone_id -> Zone
        self.lots: dict[str, ParkingLot] = {}             # lot_id -> ParkingLot
        self.gates: dict[str, Gate] = {}                  # gate_id -> Gate
        self.citations: dict[str, Citation] = {}          # citation_id -> Citation
        self.appeals: dict[str, Appeal] = {}              # appeal_id -> Appeal
        self.visitor_passes: dict[str, VisitorPass] = {}  # pass_id -> VisitorPass
        self.access_events: list[AccessEvent] = []

    # ---- users ----
    def add_user(self, user: User, password: str) -> None:
        self.identity.register(user, password)

    def restore_user(self, user: User, stored_password: str) -> None:
        """Re-add a user loaded from the database (the password is already hashed)."""
        self.identity.restore(user, stored_password)

    def get_user(self, user_id: str) -> User | None:
        return self.identity.get(user_id)

    # ---- vehicles ----
    def add_vehicle(self, vehicle: Vehicle) -> None:
        self.vehicles[vehicle.plate_number] = vehicle

    def get_vehicle(self, plate_number: str) -> Vehicle | None:
        return self.vehicles.get(plate_number)

    def vehicle_for_user(self, user_id: str) -> Vehicle | None:
        for v in self.vehicles.values():
            if v.owner_id == user_id:
                return v
        return None

    # ---- permits ----
    def add_permit(self, permit: Permit) -> None:
        self.permits[permit.permit_id] = permit
        vehicle = self.get_vehicle(permit.plate_number)
        if vehicle:
            vehicle.add_permit(permit)

    def get_permit(self, permit_id: str) -> Permit | None:
        return self.permits.get(permit_id)

    # ---- payments ----
    def add_payment(self, payment: Payment) -> None:
        self.payments[payment.payment_id] = payment

    # ---- zones / lots / gates ----
    def add_zone(self, zone: Zone) -> None:
        self.zones[zone.zone_id] = zone

    def add_lot(self, lot: ParkingLot) -> None:
        self.lots[lot.lot_id] = lot
        zone = self.zones.get(lot.zone_id)
        if zone:
            zone.add_lot(lot)

    def add_gate(self, gate: Gate) -> None:
        self.gates[gate.gate_id] = gate
        lot = self.lots.get(gate.lot_id)
        if lot:
            lot.add_gate(gate)

    # ---- citations / appeals ----
    def add_citation(self, citation: Citation) -> None:
        self.citations[citation.citation_id] = citation
        vehicle = self.get_vehicle(citation.plate_number)
        if vehicle:
            vehicle.add_citation(citation)

    def add_appeal(self, appeal: Appeal) -> None:
        self.appeals[appeal.appeal_id] = appeal

    def citations_for_vehicle(self, plate_number: str) -> list[Citation]:
        vehicle = self.get_vehicle(plate_number)
        return vehicle.citations if vehicle else []

    def citations_for_user(self, user_id: str) -> list[Citation]:
        vehicle = self.vehicle_for_user(user_id)
        return vehicle.citations if vehicle else []

    def appeal_for_citation(self, citation_id: str) -> Appeal | None:
        for a in self.appeals.values():
            if a.citation_id == citation_id:
                return a
        return None

    # ---- visitor passes ----
    def add_visitor_pass(self, vp: VisitorPass) -> None:
        self.visitor_passes[vp.pass_id] = vp

    def passes_for_host(self, host_id: str, visit_date) -> list[VisitorPass]:
        return [p for p in self.visitor_passes.values()
                if p.host_id == host_id and p.visit_date == visit_date]

    # ---- access events ----
    def log_event(self, event: AccessEvent) -> None:
        self.access_events.append(event)
