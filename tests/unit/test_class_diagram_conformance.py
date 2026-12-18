"""UNIT LEVEL - does the code still match the SRS Section 11 Class Diagram?

Brief, requirement 1: "Implement the core class structure from the Section 11
Class Diagram". This test is the executable proof: every one of the 17
diagram classes exists, every listed operation exists (as a method on the
class, or - where the refined SOLID design moved it - on a named controller),
and the four relationships (generalization, aggregation, composition,
association) are present.
"""
import inspect
import unittest
from datetime import datetime

from scppms.controllers import AccessController, CitationController
from scppms.enums import GateDirection, OfficerType, UserType
from scppms.models import (
    AccessEvent, Admin, Appeal, Citation, Gate, Officer, ParkingLot, Payment,
    Permit, Staff, Student, User, Vehicle, Visitor, VisitorPass, Zone,
)

# diagram operation (camelCase)  ->  python name. Tuples point at a controller
# when the refined design moved a use-case operation out of an entity (SRP).
OPERATIONS = {
    User:        ["user_id", "get_role", "get_daily_pass_limit", "notify"],
    Student:     ["get_role", "get_daily_pass_limit"],
    Staff:       ["get_role", "get_daily_pass_limit"],
    Visitor:     ["get_role", "verify_phone"],
    Admin:       ["get_role"],
    Officer:     ["get_role"],
    Vehicle:     ["get_active_permit", "count_overdue_citations", "is_tow_eligible"],
    Permit:      ["activate", "renew", "cancel", "suspend", "expire", "is_valid_for"],
    Citation:    ["mark_paid", "mark_overdue_if_due", "open_appeal", "apply_decision"],
    Payment:     ["confirm", "fail", "refund"],
    Appeal:      ["decide", "is_open"],
    VisitorPass: ["approve", "generate_qr", "validate_qr"],
    Zone:        ["allows"],
    ParkingLot:  ["get_occupancy", "get_free_spaces", "is_full", "record_entry", "record_exit"],
    Gate:        ["open", "keep_closed", "refresh_cache"],
    AccessEvent: ["get_summary"],
    AccessController: ["check_plate", "check_qr", "override"],
}
MOVED_TO_CONTROLLERS = {                     # diagram -> (controller, method)
    "Admin.decideAppeal":   (CitationController, "decide_appeal"),
    "Admin.overrideGate":   (AccessController, "override"),
    "Officer.issueCitation": (CitationController, "issue_citation"),
}


class ClassDiagramConformanceTests(unittest.TestCase):

    def test_there_are_exactly_17_classes(self):
        self.assertEqual(17, len(OPERATIONS))

    def test_every_operation_exists(self):
        for cls, names in OPERATIONS.items():
            for name in names:
                with self.subTest(f"{cls.__name__}.{name}"):
                    self.assertTrue(hasattr(cls, name), f"{cls.__name__} lacks {name}")

    def test_operations_moved_to_controllers_exist_there(self):
        for diagram_name, (controller, method) in MOVED_TO_CONTROLLERS.items():
            with self.subTest(diagram_name):
                self.assertTrue(callable(getattr(controller, method)))

    # ---- generalization -------------------------------------------------
    def test_user_is_abstract_and_five_kinds_inherit(self):
        self.assertTrue(inspect.isabstract(User))
        for sub in (Student, Staff, Visitor, Admin, Officer):
            with self.subTest(sub.__name__):
                self.assertTrue(issubclass(sub, User))
                self.assertFalse(inspect.isabstract(sub))

    def test_officer_covers_peo_and_police(self):
        self.assertEqual({"PEO", "POLICE"}, {t.value for t in OfficerType})

    # ---- aggregation / composition / associations ---------------------
    def test_zone_aggregates_lots(self):
        zone, lot = Zone("Z", "Zone", UserType.STUDENT), ParkingLot("L", "Lot", 5, "Z")
        zone.add_lot(lot)
        self.assertIn(lot, zone.lots)

    def test_lot_composes_gates(self):
        lot, gate = ParkingLot("L", "Lot", 5, "Z"), Gate("G", "L", GateDirection.ENTRY)
        lot.add_gate(gate)
        self.assertEqual([gate], lot.gates)

    def test_citation_composes_appeal_and_vehicle_receives_citations(self):
        self.assertTrue(hasattr(Vehicle, "add_citation"))
        self.assertTrue(hasattr(Vehicle, "add_permit"))
        appeal = Appeal(None, "C1", "reason", datetime(2026, 1, 1))     # owned by citation C1
        self.assertEqual("C1", appeal.citation_id)

    def test_user_owns_at_most_one_vehicle(self):
        """Multiplicity User 1 --- 0..1 Vehicle (BR-01) is enforced, not just drawn."""
        from tests.support import build_world
        from scppms.exceptions import VehicleAlreadyRegistered
        w = build_world()
        with self.assertRaises(VehicleAlreadyRegistered):
            w.vehicles.register_vehicle("S001", "NEW-999")

    # ---- enumerations listed in the diagram note --------------------------
    def test_enumerations_match_the_diagram_note(self):
        from scppms import enums
        expected = {
            "Role": {"STUDENT", "STAFF", "VISITOR", "PEO", "POLICE", "ADMIN", "FINANCE"},
            "PermitStatus": {"PENDING_PAYMENT", "ACTIVE", "EXPIRED", "SUSPENDED", "CANCELLED"},
            "CitationStatus": {"ISSUED", "UNDER_APPEAL", "PAID", "OVERDUE", "DISMISSED"},
            "AppealDecision": {"PENDING", "UPHELD", "DISMISSED"},
            "PassStatus": {"REQUESTED", "APPROVED", "REJECTED", "USED", "EXPIRED", "CANCELLED"},
            "PaymentStatus": {"PENDING", "SUCCESS", "FAILED", "REFUNDED"},
            "ViolationCode": {"V01", "V02", "V03", "V04", "V05", "V06"},
            "GateDirection": {"ENTRY", "EXIT"},
            "EventType": {"ENTRY", "EXIT", "OVERRIDE"},
            "UserType": {"STUDENT", "STAFF", "VISITOR"},
        }
        for name, values in expected.items():
            with self.subTest(name):
                self.assertEqual(values, {m.value for m in getattr(enums, name)})


class GateBehaviourTests(unittest.TestCase):
    """Gate.open() / Gate.keepClosed(reason) from the diagram."""

    def setUp(self):
        self.gate = Gate("G1", "L1", GateDirection.ENTRY)

    def test_new_gate_is_closed(self):
        self.assertFalse(self.gate.is_open)

    def test_open_then_keep_closed(self):
        self.gate.open()
        self.assertTrue(self.gate.is_open)
        self.gate.keep_closed("Wrong zone")
        self.assertFalse(self.gate.is_open)
        self.assertEqual("Wrong zone", self.gate.last_reason)

    def test_access_controller_drives_the_gate(self):
        from tests.support import build_world
        from scppms.enums import PermitType
        w = build_world()
        w.permits.apply_for_permit("S001", PermitType.STUDENT_SEMESTER, "Z-STU")
        gate = w.store.gates["G-STU-IN"]
        w.access.check_plate("ZZZ", "G-STU-IN")
        self.assertFalse(gate.is_open)
        self.assertIn("No valid permit", gate.last_reason)
        w.access.check_plate("CAI1111", "G-STU-IN")
        self.assertTrue(gate.is_open)


if __name__ == "__main__":
    unittest.main()
