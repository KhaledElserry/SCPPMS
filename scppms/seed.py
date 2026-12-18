"""Demo seed data: a handful of users, vehicles, zones, lots and gates so
the CLI has something to show on first run. Not a requirement of the
SRS -- purely a convenience for manual testing / demos."""
from __future__ import annotations

from .enums import GateDirection, OfficerType, UserType
from .models import Admin, FinanceOfficer, Gate, Officer, ParkingLot, Staff, Student, Vehicle, Visitor, Zone
from .store import Store


def seed(store: Store) -> None:
    # ---- users (password == user_id for every demo account, for simplicity) ----
    users = [
        (Student("S001", "Sara Ahmed", "sara@cu.edu.eg", "Engineering"), "S001"),
        (Student("S002", "Omar Khaled", "omar@cu.edu.eg", "Computers & AI"), "S002"),
        (Student("S003", "Mariam Hassan", "mariam@cu.edu.eg", "Science"), "S003"),   # no vehicle yet (AT-03/04)
        (Staff("T001", "Dr. Mona Saeed", "mona@cu.edu.eg", "Faculty of Engineering"), "T001"),
        (Admin("A001", "Admin Hassan", "hassan@cu.edu.eg"), "A001"),
        (Officer("P001", "Officer Ali", "ali@cu.edu.eg", "B-101", OfficerType.PEO), "P001"),
        (Officer("K001", "Captain Nabil", "nabil@cu.edu.eg", "K-01", OfficerType.POLICE), "K001"),
        (FinanceOfficer("F001", "Finance Noha", "noha@cu.edu.eg"), "F001"),
        (Visitor("V001", "Guest Visitor", "guest@example.com"), "V001"),
    ]
    for user, password in users:
        store.add_user(user, password)

    # ---- vehicles (one each, BR-01) ----
    store.add_vehicle(Vehicle("CAI1234", "S001", "Hyundai", "Elantra", "White"))
    store.add_vehicle(Vehicle("CAI5678", "S002", "Kia", "Rio", "Red"))
    store.add_vehicle(Vehicle("CAI9999", "T001", "Toyota", "Corolla", "Black"))

    # ---- zones / lots / gates ----
    z_student = Zone("Z-STU", "Student Zone", UserType.STUDENT)
    z_staff = Zone("Z-STF", "Staff Zone", UserType.STAFF)
    z_visitor = Zone("Z-VIS", "Visitor Zone", UserType.VISITOR)
    for z in (z_student, z_staff, z_visitor):
        store.add_zone(z)

    store.add_lot(ParkingLot("L-STU-1", "Student Lot 1", capacity=3, zone_id="Z-STU"))
    store.add_lot(ParkingLot("L-STF-1", "Staff Lot 1", capacity=2, zone_id="Z-STF"))
    store.add_lot(ParkingLot("L-VIS-1", "Visitor Lot 1", capacity=2, zone_id="Z-VIS"))

    store.add_gate(Gate("G-STU-IN", "L-STU-1", GateDirection.ENTRY))
    store.add_gate(Gate("G-STU-OUT", "L-STU-1", GateDirection.EXIT))
    store.add_gate(Gate("G-STF-IN", "L-STF-1", GateDirection.ENTRY))
    store.add_gate(Gate("G-STF-OUT", "L-STF-1", GateDirection.EXIT))
    store.add_gate(Gate("G-VIS-IN", "L-VIS-1", GateDirection.ENTRY))
    store.add_gate(Gate("G-VIS-OUT", "L-VIS-1", GateDirection.EXIT))
