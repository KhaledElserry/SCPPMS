"""INTEGRATION LEVEL - gate logic across AccessController, Lot, Permit, VisitorPass."""
import unittest
from datetime import date

from scppms.enums import PermitType, ViolationCode
from scppms.exceptions import DailyPassLimitReached
from scppms.models import Vehicle

from tests.support import build_world


class GateDecisionTests(unittest.TestCase):

    def setUp(self):
        self.w = build_world()
        self.w.permits.apply_for_permit("S001", PermitType.STUDENT_SEMESTER, "Z-STU")
        self.w.permits.apply_for_permit("S002", PermitType.STUDENT_SEMESTER, "Z-STU")

    def test_lot_full_denies_the_next_car(self):
        """Lot capacity is 2 -> third distinct car is refused (BR-13)."""
        self.w.store.add_vehicle(Vehicle("CAI4444", "S003"))
        self.w.permits.apply_for_permit("S003", PermitType.STUDENT_SEMESTER, "Z-STU")
        self.assertTrue(self.w.access.check_plate("CAI1111", "G-STU-IN").granted)
        self.assertTrue(self.w.access.check_plate("CAI2222", "G-STU-IN").granted)     # now 2/2
        denied = self.w.access.check_plate("CAI4444", "G-STU-IN")
        self.assertFalse(denied.granted)
        self.assertIn("full", denied.reason.lower())

    def test_exit_then_reentry_is_allowed(self):
        """Anti-passback only blocks entry-after-entry, not entry-after-exit (BR-08)."""
        self.assertTrue(self.w.access.check_plate("CAI1111", "G-STU-IN").granted)
        self.assertTrue(self.w.access.check_plate("CAI1111", "G-STU-OUT").granted)
        self.assertTrue(self.w.access.check_plate("CAI1111", "G-STU-IN").granted)
        self.assertEqual(1, self.w.store.lots["L-STU-1"].get_occupancy())

    def test_unknown_plate_is_denied_not_crashing(self):
        ev = self.w.access.check_plate("ZZZ9999", "G-STU-IN")
        self.assertFalse(ev.granted)
        self.assertIn("No valid permit", ev.reason)

    def test_every_decision_is_logged(self):
        self.w.access.check_plate("CAI1111", "G-STU-IN")
        self.w.access.check_plate("ZZZ9999", "G-STU-IN")
        self.assertEqual([True, False], [e.granted for e in self.w.store.access_events])

    def test_suspended_permit_is_denied_at_gate(self):
        for _ in range(3):
            self.w.citations.issue_citation("CAI1111", ViolationCode.V06, "gps", ["p.jpg"], "P001")
        self.w.clock.advance(days=15)
        self.w.citations.sweep_overdue()
        self.assertFalse(self.w.access.check_plate("CAI1111", "G-STU-IN").granted)

    def test_expired_permit_denied_after_grace(self):
        permit = self.w.store.get_vehicle("CAI1111").get_active_permit()
        self.w.clock.advance(days=121, minutes=16)
        self.w.permits.sweep_expirations()
        self.assertFalse(self.w.access.check_plate("CAI1111", "G-STU-IN").granted)


class PlateLookupTests(unittest.TestCase):
    """FR12: the officer must see *why* a plate is not admitted."""

    def setUp(self):
        self.w = build_world()

    def test_unknown_plate(self):
        self.assertEqual({"plate": "ZZZ", "found": False}, self.w.access.look_up_plate("ZZZ"))

    def test_registered_plate_without_permit(self):
        self.assertEqual("NONE", self.w.access.look_up_plate("CAI1111")["permit_status"])

    def test_suspended_permit_is_reported_as_suspended_not_none(self):
        self.w.permits.apply_for_permit("S001", PermitType.STUDENT_SEMESTER, "Z-STU")
        for _ in range(3):
            self.w.citations.issue_citation("CAI1111", ViolationCode.V06, "gps", ["p.jpg"], "P001")
        self.w.clock.advance(days=15)
        self.w.citations.sweep_overdue()
        info = self.w.access.look_up_plate("CAI1111")
        self.assertEqual("SUSPENDED", info["permit_status"])
        self.assertTrue(info["tow_eligible"])
        self.assertEqual(3, len(info["open_citations"]))


class QrGateTests(unittest.TestCase):

    def setUp(self):
        self.w = build_world()
        self.today = self.w.clock.now().date()

    def test_visitor_lot_full_denies_qr_entry(self):
        a = self.w.visitor_passes.request_pass("S001", "G1", "0100", "V1", self.today)
        b = self.w.visitor_passes.request_pass("S001", "G2", "0101", "V2", self.today)
        self.assertTrue(self.w.access.check_qr(a.generate_qr(self.w.clock.now()), "G-VIS-IN").granted)
        ev = self.w.access.check_qr(b.generate_qr(self.w.clock.now()), "G-VIS-IN")   # capacity 1
        self.assertFalse(ev.granted)
        self.assertIn("full", ev.reason.lower())

    def test_stale_qr_is_denied(self):
        vp = self.w.visitor_passes.request_pass("S001", "G1", "0100", "V1", self.today)
        token = vp.generate_qr(self.w.clock.now())
        self.w.clock.advance(seconds=31)
        self.assertFalse(self.w.access.check_qr(token, "G-VIS-IN").granted)

    def test_garbage_qr_is_denied_not_crashing(self):
        self.assertFalse(self.w.access.check_qr("hello", "G-VIS-IN").granted)


class VisitorLimitBoundaryTests(unittest.TestCase):

    def setUp(self):
        self.w = build_world()

    def _request(self, host, n, day):
        return self.w.visitor_passes.request_pass(host, f"G{n}", f"010{n}", f"V{n}", day)

    def test_limit_boundaries_student_and_staff(self):
        """Boundary values around the limit: limit-1 ok, limit ok, limit+1 refused."""
        day = date(2026, 5, 1)
        for host, limit in (("S001", 2), ("T001", 5)):
            with self.subTest(host):
                for n in range(limit):
                    self._request(host, n, day)
                with self.assertRaises(DailyPassLimitReached):
                    self._request(host, 99, day)

    def test_limit_is_per_day(self):
        self._request("S001", 1, date(2026, 5, 1))
        self._request("S001", 2, date(2026, 5, 1))
        self.assertIsNotNone(self._request("S001", 3, date(2026, 5, 2)))

    def test_limit_is_per_host(self):
        for n in range(2):
            self._request("S001", n, date(2026, 5, 1))
        self.assertIsNotNone(self._request("S002", 5, date(2026, 5, 1)))

    def test_cancelled_pass_frees_a_slot(self):
        day = date(2026, 5, 1)
        first = self._request("S001", 1, day)
        self._request("S001", 2, day)
        self.w.visitor_passes.cancel_pass(first.pass_id)
        self.assertIsNotNone(self._request("S001", 3, day))

    def test_past_date_boundary(self):
        """Today is allowed; yesterday is refused."""
        today = self.w.clock.now().date()
        self.assertIsNotNone(self._request("S001", 1, today))
        with self.assertRaises(ValueError):
            self._request("S001", 2, date(2025, 12, 31))


if __name__ == "__main__":
    unittest.main()
