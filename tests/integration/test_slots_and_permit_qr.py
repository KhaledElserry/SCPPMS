"""INTEGRATION - parking slots (derived from the gate log) and the permit QR.

Slots are not stored anywhere: replaying the granted ENTRY/EXIT events of a lot
gives "which plate is in which bay", so the map survives a restart for free
(same idea as anti-passback, NFR7).
"""
import unittest

from scppms.enums import PermitType

from tests.support import build_world


def entry(w, plate, gate="G-STU-IN"):
    return w.access.check_plate(plate, gate)


class SlotAssignmentTests(unittest.TestCase):

    def setUp(self):
        self.w = build_world()
        for uid in ("S001", "S002"):
            self.w.permits.apply_for_permit(uid, PermitType.STUDENT_SEMESTER, "Z-STU")

    def test_an_empty_lot_has_every_slot_free(self):
        self.assertEqual({}, self.w.access.slot_occupancy("L-STU-1"))

    def test_cars_take_the_lowest_free_slot_in_order(self):
        entry(self.w, "CAI1111"); entry(self.w, "CAI2222")
        self.assertEqual({1: "CAI1111", 2: "CAI2222"}, self.w.access.slot_occupancy("L-STU-1"))

    def test_an_exit_frees_the_slot_and_the_next_car_reuses_it(self):
        entry(self.w, "CAI1111"); entry(self.w, "CAI2222")
        self.w.access.check_plate("CAI1111", "G-STU-OUT")
        self.assertEqual({2: "CAI2222"}, self.w.access.slot_occupancy("L-STU-1"))
        entry(self.w, "CAI1111")
        self.assertEqual({1: "CAI1111", 2: "CAI2222"}, self.w.access.slot_occupancy("L-STU-1"))

    def test_a_denied_entry_takes_no_slot(self):
        entry(self.w, "CAI1111")
        entry(self.w, "CAI1111")                                   # anti-passback: denied
        entry(self.w, "UNKNOWN")                                   # no permit: denied
        self.assertEqual({1: "CAI1111"}, self.w.access.slot_occupancy("L-STU-1"))

    def test_slot_of_a_plate_names_lot_and_slot(self):
        entry(self.w, "CAI2222")
        self.assertEqual(("L-STU-1", 1), self.w.access.slot_of("CAI2222"))
        self.assertIsNone(self.w.access.slot_of("CAI1111"))

    def test_lots_do_not_share_slots(self):
        self.w.permits.apply_for_permit("T001", PermitType.STAFF_ANNUAL, "Z-STF")
        entry(self.w, "CAI1111"); self.w.access.check_plate("CAI3333", "G-STF-IN")
        self.assertEqual({1: "CAI3333"}, self.w.access.slot_occupancy("L-STF-1"))
        self.assertEqual({1: "CAI1111"}, self.w.access.slot_occupancy("L-STU-1"))

    def test_history_lists_granted_and_denied_events_newest_first(self):
        entry(self.w, "CAI1111"); entry(self.w, "CAI1111")
        self.w.access.check_plate("CAI1111", "G-STU-OUT")
        events = self.w.access.history_for_plate("CAI1111")
        self.assertEqual(["EXIT", "ENTRY", "ENTRY"], [e.type.value for e in events])
        self.assertEqual([True, False, True], [e.granted for e in events])
        self.assertEqual([], self.w.access.history_for_plate("CAI2222"))


class PermitQrTests(unittest.TestCase):

    def setUp(self):
        self.w = build_world()
        self.permit = self.w.permits.apply_for_permit("S001", PermitType.STUDENT_SEMESTER, "Z-STU")

    def test_a_valid_permit_qr_opens_the_right_gate_and_takes_a_slot(self):
        token = self.w.access.issue_permit_qr(self.permit.permit_id)
        event = self.w.access.check_qr(token, "G-STU-IN")
        self.assertTrue(event.granted)
        self.assertEqual("CAI1111", event.credential)
        self.assertEqual(("L-STU-1", 1), self.w.access.slot_of("CAI1111"))
        self.assertTrue(self.w.store.gates["G-STU-IN"].is_open)

    def test_the_qr_expires_after_its_30_second_window(self):
        token = self.w.access.issue_permit_qr(self.permit.permit_id)
        self.w.clock.advance(seconds=31)
        event = self.w.access.check_qr(token, "G-STU-IN")
        self.assertFalse(event.granted)
        self.assertEqual("Invalid or expired QR code", event.reason)

    def test_a_tampered_token_is_refused(self):
        token = self.w.access.issue_permit_qr(self.permit.permit_id)
        pid, bucket, sig = token.split(".")
        for bad in (f"{pid}.{bucket}.{'0' * 16}", f"{pid}.{int(bucket) + 1}.{sig}", f"{pid}.{bucket}", "garbage"):
            with self.subTest(bad=bad):
                self.assertFalse(self.w.access.check_qr(bad, "G-STU-IN").granted)

    def test_a_token_from_another_server_key_is_refused(self):
        from scppms.controllers import AccessController
        other = AccessController(self.w.store, self.w.clock)       # different random key
        token = other.issue_permit_qr(self.permit.permit_id)
        self.assertFalse(self.w.access.check_qr(token, "G-STU-IN").granted)

    def test_wrong_zone_gate_refuses_the_qr(self):
        token = self.w.access.issue_permit_qr(self.permit.permit_id)
        event = self.w.access.check_qr(token, "G-STF-IN")
        self.assertFalse(event.granted)
        self.assertEqual("Wrong zone or expired", event.reason)

    def test_a_second_scan_while_inside_is_anti_passback(self):
        self.w.access.check_qr(self.w.access.issue_permit_qr(self.permit.permit_id), "G-STU-IN")
        event = self.w.access.check_qr(self.w.access.issue_permit_qr(self.permit.permit_id), "G-STU-IN")
        self.assertFalse(event.granted)
        self.assertIn("anti-passback", event.reason)

    def test_only_active_permits_get_a_qr(self):
        self.w.permits.cancel_permit(self.permit.permit_id)
        with self.assertRaises(ValueError):
            self.w.access.issue_permit_qr(self.permit.permit_id)
        with self.assertRaises(ValueError):
            self.w.access.issue_permit_qr("no-such-permit")

    def test_a_suspended_permit_qr_is_refused_at_the_gate(self):
        token = self.w.access.issue_permit_qr(self.permit.permit_id)
        self.permit.suspend()
        self.assertFalse(self.w.access.check_qr(token, "G-STU-IN").granted)

    def test_a_full_lot_refuses_the_qr(self):
        self.w.permits.apply_for_permit("S002", PermitType.STUDENT_SEMESTER, "Z-STU")
        entry(self.w, "CAI2222")
        self.w.store.lots["L-STU-1"].record_entry()                # capacity is 2
        event = self.w.access.check_qr(self.w.access.issue_permit_qr(self.permit.permit_id), "G-STU-IN")
        self.assertEqual("Lot full", event.reason)

    def test_qr_codes_are_for_entry_gates_only(self):
        token = self.w.access.issue_permit_qr(self.permit.permit_id)
        event = self.w.access.check_qr(token, "G-STU-OUT")
        self.assertFalse(event.granted)
        self.assertEqual("QR codes are for entry gates", event.reason)

    def test_visitor_qr_still_works_next_to_permit_qr(self):
        from datetime import date
        vp = self.w.visitor_passes.request_pass("S001", "Karim", "0100", "VIS1", date(2026, 1, 1))
        event = self.w.access.check_qr(vp.generate_qr(self.w.clock.now()), "G-VIS-IN")
        self.assertTrue(event.granted)
        self.assertEqual(("L-VIS-1", 1), self.w.access.slot_of("VIS1"))


if __name__ == "__main__":
    unittest.main()
