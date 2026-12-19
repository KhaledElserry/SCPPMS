"""Shared test fixtures (the "Arrange" part, written once).

In JUnit this is what @BeforeEach builds. With unittest the same thing
is done in setUp(); every test class calls ``build_world()`` there, so
each test starts with a brand-new, isolated world (F.I.R.S.T.: Independent).
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dataclasses import dataclass

from scppms.clock import FakeClock
from scppms.controllers import (
    AccessController, AccountController, CitationController, PermitController,
    ReportController, VehicleController, VisitorPassController,
)
from scppms.external import FakeIdentityProvider

FakeIdentityProvider.ITERATIONS = 1      # tests create hundreds of users; real hashing cost is not what they test
from scppms.enums import GateDirection, OfficerType, UserType
from scppms.external import ConsoleNotifier, FakePaymentGateway
from scppms.models import (
    Admin, FinanceOfficer, Gate, Officer, ParkingLot, Staff, Student,
    Vehicle, Visitor, Zone,
)
from scppms.store import Store


class SilentNotifier(ConsoleNotifier):
    """Same as ConsoleNotifier but does not print: keeps test output clean."""

    def send(self, user_id, message):
        self.log.append((user_id, message))


@dataclass
class World:
    store: Store
    clock: FakeClock
    gateway: FakePaymentGateway
    notifier: SilentNotifier
    permits: PermitController
    access: AccessController
    citations: CitationController
    visitor_passes: VisitorPassController
    reports: ReportController
    vehicles: VehicleController
    accounts: AccountController


def build_store() -> Store:
    s = Store()
    s.add_user(Student("S001", "Sara Ahmed", "sara@cu.edu.eg", "Engineering"), "pw")
    s.add_user(Student("S002", "Omar Khaled", "omar@cu.edu.eg", "Computers"), "pw")
    s.add_user(Student("S003", "No Car", "nocar@cu.edu.eg", "Science"), "pw")
    s.add_user(Staff("T001", "Dr. Mona", "mona@cu.edu.eg", "Engineering"), "pw")
    s.add_user(Admin("A001", "Admin Hassan", "hassan@cu.edu.eg"), "pw")
    s.add_user(Officer("P001", "Officer Ali", "ali@cu.edu.eg", "B-1", OfficerType.PEO), "pw")
    s.add_user(Officer("K001", "Capt. Nabil", "nabil@cu.edu.eg", "K-1", OfficerType.POLICE), "pw")
    s.add_user(FinanceOfficer("F001", "Finance Noha", "noha@cu.edu.eg"), "pw")
    s.add_user(Visitor("V001", "Guest Visitor", "guest@example.com"), "pw")

    s.add_vehicle(Vehicle("CAI1111", "S001", "Hyundai", "Elantra", "White"))
    s.add_vehicle(Vehicle("CAI2222", "S002", "Kia", "Rio", "Red"))
    s.add_vehicle(Vehicle("CAI3333", "T001", "Toyota", "Corolla", "Black"))

    for z in (Zone("Z-STU", "Student Zone", UserType.STUDENT),
              Zone("Z-STF", "Staff Zone", UserType.STAFF),
              Zone("Z-VIS", "Visitor Zone", UserType.VISITOR)):
        s.add_zone(z)
    s.add_lot(ParkingLot("L-STU-1", "Student Lot 1", capacity=2, zone_id="Z-STU"))
    s.add_lot(ParkingLot("L-STF-1", "Staff Lot 1", capacity=2, zone_id="Z-STF"))
    s.add_lot(ParkingLot("L-VIS-1", "Visitor Lot 1", capacity=1, zone_id="Z-VIS"))
    s.add_gate(Gate("G-STU-IN", "L-STU-1", GateDirection.ENTRY))
    s.add_gate(Gate("G-STU-OUT", "L-STU-1", GateDirection.EXIT))
    s.add_gate(Gate("G-STF-IN", "L-STF-1", GateDirection.ENTRY))
    s.add_gate(Gate("G-VIS-IN", "L-VIS-1", GateDirection.ENTRY))
    return s


def build_world() -> World:
    store = build_store()
    clock = FakeClock()          # 2026-01-01 08:00, fully controllable
    gateway = FakePaymentGateway()
    notifier = SilentNotifier()
    return World(
        store=store, clock=clock, gateway=gateway, notifier=notifier,
        permits=PermitController(store, clock, gateway, notifier),
        access=AccessController(store, clock),
        citations=CitationController(store, clock, gateway, notifier),
        visitor_passes=VisitorPassController(store, clock, notifier),
        reports=ReportController(store),
        vehicles=VehicleController(store, notifier),
        accounts=AccountController(store, notifier),
    )
