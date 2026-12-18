"""
VehicleController - FR2 (Register a vehicle), BR-01 (one primary vehicle).

This logic used to live inside the CLI view. A view must not own business
rules (MVC), so it now sits in a controller that the CLI - or any future
web UI - simply calls.
"""
from __future__ import annotations

from ..exceptions import PlateAlreadyRegistered, VehicleAlreadyRegistered
from ..external import Notifier
from ..models import Vehicle
from ..store import Store


class VehicleController:
    def __init__(self, store: Store, notifier: Notifier):
        self.store = store
        self.notifier = notifier

    def register_vehicle(self, user_id: str, plate_number: str,
                         make: str = "", model: str = "", color: str = "") -> Vehicle:
        plate = (plate_number or "").strip().upper()
        if not plate:
            raise ValueError("Plate number is required")
        if self.store.get_user(user_id) is None:
            raise ValueError(f"Unknown user {user_id}")
        if self.store.get_vehicle(plate) is not None:
            raise PlateAlreadyRegistered("Plate already registered")
        if self.store.vehicle_for_user(user_id) is not None:
            raise VehicleAlreadyRegistered("You already have a registered vehicle (BR-01)")
        vehicle = Vehicle(plate, user_id, make, model, color)
        self.store.add_vehicle(vehicle)
        self.notifier.send(user_id, f"Vehicle {plate} registered.")
        return vehicle
