"""
ACCEPTANCE LEVEL - all 21 tests of SRS Section 10 (AT-01 .. AT-21).

Lecture mapping (Software Testing and JUnit):
  * Level ........ Acceptance (slide 4): "does it meet the user's need?"
  * Pattern ...... every test is Arrange / Act / Assert (slide 6)
  * @BeforeEach .. setUp()  -> a fresh world per test (slides 7, 10: Independent)
  * @DisplayName . the first docstring line of each test
  * assertThrows . self.assertRaises(...)
  * assertAll .... self.subTest(...) (all failures reported, not only the first)
  * ★ = the five tests the SRS marks for automation (the brief needs >= 3)

Each docstring quotes the Inputs and Expected columns of the SRS table.
"""
import time
import unittest
from datetime import date, timedelta

from scppms.enums import (
    CitationStatus, PassStatus, PermitStatus, PermitType, ViolationCode,
)
from scppms.exceptions import (
    AppealWindowClosed, DailyPassLimitReached, NotAuthorized, PaymentFailed,
    PlateAlreadyRegistered, RenewalWindowClosed,
)
from scppms.models.lot import ParkingLot

from tests.support import build_world


class AcceptanceTests(unittest.TestCase):

    def setUp(self):                      # == @BeforeEach
        self.w = build_world()

    # ------------------------------------------------------------ FR1
    def test_AT01_login_valid_student_sees_only_student_functions(self):
        """AT-01 | Log in with a valid student account.
        Expected: logged in as a student; PEO / Admin functions not offered."""
        # Act
        user = self.w.store.identity.authenticate("S001", "pw")
        # Assert
        self.assertIsNotNone(user)
        self.assertEqual("STUDENT", user.get_role().value)
        # RBAC in the view is checked end-to-end in tests/system/test_cli.py

    def test_AT02_login_wrong_credentials_denied(self):
        """AT-02 | Wrong password at the IdP -> access denied, no session."""
        self.assertIsNone(self.w.store.identity.authenticate("S001", "WRONG"))
        self.assertIsNone(self.w.store.identity.authenticate("NOBODY", "pw"))

    # ------------------------------------------------------------ FR2
    def test_AT03_register_vehicle(self):
        """AT-03 | User with no vehicle registers plate ABC-123.
        Expected: vehicle saved and shown in the user's profile."""
        v = self.w.vehicles.register_vehicle("S003", "ABC-123", "Honda", "Civic", "Blue")
        self.assertIs(v, self.w.store.vehicle_for_user("S003"))
        self.assertEqual("ABC-123", v.plate_number)

    def test_AT04_register_plate_owned_by_someone_else(self):
        """AT-04 | Plate already registered to user A; user B enters it.
        Expected: rejected with 'Plate already registered'."""
        with self.assertRaises(PlateAlreadyRegistered) as ctx:     # assertThrows
            self.w.vehicles.register_vehicle("S003", "CAI1111", "Kia", "Rio", "Red")
        self.assertIn("Plate already registered", str(ctx.exception))
        self.assertIsNone(self.w.store.vehicle_for_user("S003"))

    # ------------------------------------------------------------ FR3
    def test_AT05_star_issue_permit_after_successful_payment(self):
        """AT-05 ★ | Student with vehicle, no permit; Student Semester, zone
        Z-STU; gateway SUCCESS. Expected: Pending Payment -> Active, linked
        to the plate."""
        # Act
        permit = self.w.permits.apply_for_permit("S001", PermitType.STUDENT_SEMESTER, "Z-STU")
        # Assert
        self.assertEqual(PermitStatus.ACTIVE, permit.status)
        self.assertIs(permit, self.w.store.get_vehicle("CAI1111").get_active_permit())
        self.assertEqual("CAI1111", permit.plate_number)

    def test_AT06_cancel_unpaid_request_after_48_hours(self):
        """AT-06 | Permit request is Pending Payment; clock moved 48 h ahead.
        Expected: status Cancelled and the user is notified."""
        self.w.gateway.fail_next()
        with self.assertRaises(PaymentFailed):
            self.w.permits.apply_for_permit("S001", PermitType.STUDENT_SEMESTER, "Z-STU")
        self.w.clock.advance(hours=48)
        cancelled = self.w.permits.sweep_timeouts()
        self.assertEqual(1, len(cancelled))
        self.assertEqual(PermitStatus.CANCELLED, cancelled[0].status)
        self.assertTrue(any(uid == "S001" and "cancelled" in msg.lower()
                            for uid, msg in self.w.notifier.log))

    # ------------------------------------------------------------ FR4
    def test_AT07_qr_changes_and_old_codes_stop_working(self):
        """AT-07 | Approved pass for today; read QR at t and t+30 s.
        Expected: codes differ; the code from t is rejected after 30 s."""
        vp = self.w.visitor_passes.request_pass(
            "S001", "Guest", "0100", "VIS1", self.w.clock.now().date())
        t = self.w.clock.now()
        code_t = vp.generate_qr(t)
        code_later = vp.generate_qr(t + timedelta(seconds=30))
        self.assertNotEqual(code_t, code_later)
        self.assertTrue(vp.validate_qr(code_t, t))
        self.assertFalse(vp.validate_qr(code_t, t + timedelta(seconds=30)))

    # ------------------------------------------------------------ FR5
    def test_AT08_star_occupancy_and_full_status(self):
        """AT-08 ★ | Capacity 100; 60 entries, 15 exits; then 55 more entries.
        Expected: occupancy 45 / 55 free; afterwards the lot is Full."""
        lot = ParkingLot("L-T", "Test Lot", capacity=100, zone_id="Z-T")   # Arrange
        for _ in range(60):                                                # Act
            lot.record_entry()
        for _ in range(15):
            lot.record_exit()
        with self.subTest("after 60 in / 15 out"):                         # assertAll
            self.assertEqual(45, lot.get_occupancy())
            self.assertEqual(55, lot.get_free_spaces())
            self.assertFalse(lot.is_full())
        for _ in range(55):
            lot.record_entry()
        with self.subTest("after 55 more entries"):
            self.assertEqual(100, lot.get_occupancy())
            self.assertTrue(lot.is_full())

    # ------------------------------------------------------------ FR6
    def test_AT09_issue_citation(self):
        """AT-09 | PEO issues a citation: plate with no permit, code V02, 1 photo.
        Expected: saved with time, GPS, plate, code, fine 100 EGP, Issued,
        due in 14 days; owner notified."""
        now = self.w.clock.now()
        c = self.w.citations.issue_citation(
            "CAI2222", ViolationCode.V02, "30.02N,31.20E", ["p1.jpg"], "P001")
        with self.subTest("stored data"):
            self.assertEqual("CAI2222", c.plate_number)
            self.assertEqual(now, c.issued_at)
            self.assertEqual("30.02N,31.20E", c.gps_location)
            self.assertEqual(100.0, c.fine_amount)
            self.assertEqual(CitationStatus.ISSUED, c.status)
            self.assertEqual((now + timedelta(days=14)).date(), c.due_date)
        with self.subTest("owner notified"):
            self.assertTrue(any(uid == "S002" for uid, _ in self.w.notifier.log))

    def test_AT10_citation_without_photo_is_blocked(self):
        """AT-10 | Same as AT-09 but no photo -> 'At least one photo is required'."""
        with self.assertRaises(ValueError) as ctx:
            self.w.citations.issue_citation("CAI2222", ViolationCode.V02, "gps", [], "P001")
        self.assertIn("At least one photo is required", str(ctx.exception))
        self.assertEqual([], list(self.w.store.citations.values()))

    # ------------------------------------------------------------ FR7
    def test_AT11_entry_allowed_with_valid_permit(self):
        """AT-11 | Active permit for zone Z-STU; car at a Z-STU gate; lot not
        full; car not inside. Expected: gate Open within 2 s; entry and
        occupancy recorded."""
        self.w.permits.apply_for_permit("S001", PermitType.STUDENT_SEMESTER, "Z-STU")
        started = time.perf_counter()
        event = self.w.access.check_plate("CAI1111", "G-STU-IN")
        elapsed = time.perf_counter() - started
        self.assertTrue(event.granted)
        self.assertLess(elapsed, 2.0)                       # NFR: within 2 seconds
        self.assertEqual(1, self.w.store.lots["L-STU-1"].get_occupancy())
        self.assertIn(event, self.w.store.access_events)

    def test_AT12_star_deny_wrong_zone_and_anti_passback(self):
        """AT-12 ★ | (a) Z-STU permit at a Staff-zone gate. (b) Car already
        inside tries to enter again. Expected: (a) closed, 'Wrong zone' logged.
        (b) closed, 'Already inside' logged."""
        self.w.permits.apply_for_permit("S001", PermitType.STUDENT_SEMESTER, "Z-STU")
        with self.subTest("(a) wrong zone"):
            ev = self.w.access.check_plate("CAI1111", "G-STF-IN")
            self.assertFalse(ev.granted)
            self.assertIn("wrong zone", ev.reason.lower())
        with self.subTest("(b) anti-passback"):
            self.assertTrue(self.w.access.check_plate("CAI1111", "G-STU-IN").granted)
            ev = self.w.access.check_plate("CAI1111", "G-STU-IN")
            self.assertFalse(ev.granted)
            self.assertIn("already inside", ev.reason.lower())

    # ------------------------------------------------------------ FR8
    def test_AT13_appeal_within_14_days_then_dismissed(self):
        """AT-13 | Citation issued 10 days ago; user appeals; admin Dismisses.
        Expected: Under Appeal, then Dismissed; user notified."""
        c = self.w.citations.issue_citation("CAI2222", ViolationCode.V02, "gps", ["p.jpg"], "P001")
        self.w.clock.advance(days=10)
        appeal = self.w.citations.submit_appeal(c.citation_id, "I had a permit")
        self.assertEqual(CitationStatus.UNDER_APPEAL, c.status)
        self.w.citations.decide_appeal(appeal.appeal_id, upheld=False, admin_id="A001")
        self.assertEqual(CitationStatus.DISMISSED, c.status)
        self.assertTrue(any("dismissed" in m.lower() for uid, m in self.w.notifier.log if uid == "S002"))

    def test_AT14_appeal_after_14_days_rejected(self):
        """AT-14 | Citation issued 15 days ago -> 'Appeal window closed'."""
        c = self.w.citations.issue_citation("CAI2222", ViolationCode.V02, "gps", ["p.jpg"], "P001")
        self.w.clock.advance(days=15)
        with self.assertRaises(AppealWindowClosed) as ctx:
            self.w.citations.submit_appeal(c.citation_id, "too late")
        self.assertIn("Appeal window closed", str(ctx.exception))

    # ------------------------------------------------------------ FR9
    def _active_permit_with_days_left(self, days_left):
        permit = self.w.permits.apply_for_permit("S001", PermitType.STUDENT_SEMESTER, "Z-STU")
        self.w.clock.advance(days=(permit.end_date - self.w.clock.now().date()).days - days_left)
        return permit

    def test_AT15_renew_and_cancel_permit(self):
        """AT-15 | (a) Active permit ending in 10 days. (b) ending in 30 days.
        (c) holder cancels. Expected: (a) after payment end date moves one
        period; (b) renew not allowed; (c) Cancelled and the gate denies."""
        with self.subTest("(a) 10 days left: renew after payment"):
            permit = self._active_permit_with_days_left(10)
            old_end = permit.end_date
            self.w.permits.renew_permit(permit.permit_id)
            self.assertEqual(old_end + timedelta(days=120), permit.end_date)
            self.assertEqual(2, len([p for p in self.w.store.payments.values()]))  # apply + renew
        with self.subTest("(b) 30 days left: renew refused and not charged"):
            w2 = build_world()
            p2 = w2.permits.apply_for_permit("S002", PermitType.STUDENT_SEMESTER, "Z-STU")
            w2.clock.advance(days=(p2.end_date - w2.clock.now().date()).days - 30)
            with self.assertRaises(RenewalWindowClosed):
                w2.permits.renew_permit(p2.permit_id)
            self.assertEqual(1, len(w2.store.payments))      # only the original payment
        with self.subTest("(c) cancel -> gate denies the plate"):
            self.w.permits.cancel_permit(permit.permit_id)
            self.assertEqual(PermitStatus.CANCELLED, permit.status)
            self.assertFalse(self.w.access.check_plate("CAI1111", "G-STU-IN").granted)

    # ------------------------------------------------------------ FR10
    def test_AT16_star_daily_visitor_pass_limits(self):
        """AT-16 ★ | Student host (limit 2) and staff host (limit 5).
        Expected: the 3rd student and 6th staff request are rejected; the
        earlier ones were approved."""
        day = date(2026, 4, 1)
        with self.subTest("student: 2 approved, 3rd rejected"):
            for i in range(2):
                vp = self.w.visitor_passes.request_pass("S001", f"G{i}", f"010{i}", f"V{i}", day)
                self.assertEqual(PassStatus.APPROVED, vp.status)
            with self.assertRaises(DailyPassLimitReached):
                self.w.visitor_passes.request_pass("S001", "G3", "0103", "V3", day)
        with self.subTest("staff: 5 approved, 6th rejected"):
            for i in range(5):
                vp = self.w.visitor_passes.request_pass("T001", f"H{i}", f"011{i}", f"W{i}", day)
                self.assertEqual(PassStatus.APPROVED, vp.status)
            with self.assertRaises(DailyPassLimitReached):
                self.w.visitor_passes.request_pass("T001", "H6", "0116", "W6", day)

    # ------------------------------------------------------------ FR11
    def test_AT17_enter_with_valid_qr_then_denied_next_day(self):
        """AT-17 | Approved pass for today; fresh QR; visitor lot not full.
        Expected: gate opens, pass becomes Used, entry logged; the same
        pass is denied the next day."""
        vp = self.w.visitor_passes.request_pass(
            "S001", "Guest", "0100", "VIS1", self.w.clock.now().date())
        ev = self.w.access.check_qr(vp.generate_qr(self.w.clock.now()), "G-VIS-IN")
        with self.subTest("entry granted"):
            self.assertTrue(ev.granted)
            self.assertEqual(PassStatus.USED, vp.status)
            self.assertIn(ev, self.w.store.access_events)
        with self.subTest("next day denied"):
            self.w.clock.advance(days=1)
            ev2 = self.w.access.check_qr(vp.generate_qr(self.w.clock.now()), "G-VIS-IN")
            self.assertFalse(ev2.granted)

    # ------------------------------------------------------------ FR12
    def test_AT18_look_up_plate(self):
        """AT-18 | Plate with an Active permit and 1 open citation.
        Expected: status Active, zone, expiry date, 1 open citation, no flags."""
        permit = self.w.permits.apply_for_permit("S001", PermitType.STUDENT_SEMESTER, "Z-STU")
        self.w.citations.issue_citation("CAI1111", ViolationCode.V06, "gps", ["p.jpg"], "P001")
        info = self.w.access.look_up_plate("CAI1111")
        self.assertEqual("ACTIVE", info["permit_status"])
        self.assertEqual("Z-STU", info["zone"])
        self.assertEqual(permit.end_date.isoformat(), info["end_date"])
        self.assertEqual(1, len(info["open_citations"]))
        self.assertFalse(info["tow_eligible"])

    # ------------------------------------------------------------ FR13
    def test_AT19_star_tow_eligible_flag_and_restore(self):
        """AT-19 ★ | Vehicle has Overdue citations; the 3rd passes its due
        date; then all are paid. Expected: 3rd Overdue, vehicle Tow-Eligible,
        permit Suspended; after payment flag removed and permit Active."""
        permit = self.w.permits.apply_for_permit("S001", PermitType.STUDENT_SEMESTER, "Z-STU")
        issued = [self.w.citations.issue_citation("CAI1111", ViolationCode.V06, "gps", ["p.jpg"], "P001")
                  for _ in range(3)]
        self.w.clock.advance(days=15)
        self.assertEqual(3, len(self.w.citations.sweep_overdue()))
        with self.subTest("flagged and suspended"):
            self.assertTrue(self.w.store.get_vehicle("CAI1111").is_tow_eligible())
            self.assertEqual(PermitStatus.SUSPENDED, permit.status)
        for c in issued:
            self.w.citations.pay_fine(c.citation_id)
        with self.subTest("restored after payment"):
            self.assertFalse(self.w.store.get_vehicle("CAI1111").is_tow_eligible())
            self.assertEqual(PermitStatus.ACTIVE, permit.status)

    # ------------------------------------------------------------ FR14
    def test_AT20_generate_report_csv_and_pdf(self):
        """AT-20 | Admin chooses a date range; known test data loaded.
        Expected: CSV and PDF show occupancy per lot, permits, citations and
        revenue that match the test data."""
        self.w.permits.apply_for_permit("S001", PermitType.STUDENT_SEMESTER, "Z-STU")   # 500
        self.w.permits.apply_for_permit("T001", PermitType.STAFF_ANNUAL, "Z-STF")       # 1500
        c = self.w.citations.issue_citation("CAI2222", ViolationCode.V02, "gps", ["p.jpg"], "P001")
        self.w.citations.pay_fine(c.citation_id)                                         # 100
        self.w.access.check_plate("CAI1111", "G-STU-IN")
        start, end = date(2026, 1, 1), date(2026, 1, 31)
        r = self.w.reports
        with self.subTest("data matches"):
            self.assertEqual(2, len(r.permits_report(start, end)))
            self.assertEqual(1, len(r.citations_report(start, end)))
            self.assertEqual(2100.0, r.revenue_report(start, end)["total_revenue"])
            self.assertEqual(1, next(x for x in r.occupancy_report() if x["lot_id"] == "L-STU-1")["occupancy"])
        with self.subTest("CSV export"):
            csv_text = r.export_csv(r.citations_report(start, end))
            self.assertIn("CAI2222", csv_text)
            self.assertIn("V02", csv_text)
        with self.subTest("PDF export"):
            pdf = r.export_pdf("Occupancy report", r.occupancy_report())
            self.assertTrue(pdf.startswith(b"%PDF-"))
            self.assertIn(b"L-STU-1", pdf)
            self.assertTrue(pdf.rstrip().endswith(b"%%EOF"))

    # ------------------------------------------------------------ FR15
    def test_AT21_emergency_gate_override(self):
        """AT-21 | (a) Admin enters a reason. (b) Admin leaves it empty.
        (c) Student account. Expected: (a) opens, log has user/gate/time/
        reason; (b) blocked; (c) not available."""
        with self.subTest("(a) admin with reason"):
            ev = self.w.access.override("G-STU-IN", "A001", "Fire drill")
            self.assertTrue(ev.granted)
            self.assertEqual("A001", ev.credential)
            self.assertEqual("G-STU-IN", ev.gate_id)
            self.assertEqual(self.w.clock.now(), ev.time)
            self.assertEqual("Fire drill", ev.reason)
            self.assertTrue(self.w.store.gates["G-STU-IN"].is_open)      # the gate really opened
        with self.subTest("(b) empty reason blocked"):
            with self.assertRaises(ValueError):
                self.w.access.override("G-STU-IN", "A001", "   ")
        with self.subTest("(c) student not allowed"):
            with self.assertRaises(NotAuthorized):
                self.w.access.override("G-STU-IN", "S001", "let me in")
        with self.subTest("police allowed (BR-14)"):
            self.assertTrue(self.w.access.override("G-STU-IN", "K001", "Emergency").granted)


if __name__ == "__main__":
    unittest.main()
