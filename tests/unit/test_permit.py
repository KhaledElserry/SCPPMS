"""UNIT LEVEL - Permit state machine (STD1) and time rules (BR-04, BR-05, BR-07).

Techniques from the lecture (slide 9): equivalence classes + boundary values.
JUnit's @ParameterizedTest/@CsvSource == unittest's subTest() loop over rows.
"""
import unittest
from datetime import date, datetime, timedelta

from scppms.enums import PermitStatus, PermitType
from scppms.exceptions import RenewalWindowClosed
from scppms.models.permit import InvalidTransition, Permit


def make_permit(end_date=date(2026, 6, 1), requested_at=datetime(2026, 1, 1, 8, 0)):
    return Permit(None, "U1", "PLT1", PermitType.STUDENT_SEMESTER, "Z1",
                  date(2026, 1, 1), end_date, requested_at, 500.0)


class PermitStateMachineTests(unittest.TestCase):

    def setUp(self):                                    # @BeforeEach
        self.permit = make_permit()

    def test_new_permit_is_pending_payment(self):
        self.assertEqual(PermitStatus.PENDING_PAYMENT, self.permit.status)

    def test_status_is_read_only_encapsulation(self):
        """Encapsulation: nobody can set status from outside; only transitions."""
        with self.assertRaises(AttributeError):
            self.permit.status = PermitStatus.ACTIVE

    def test_allowed_transitions(self):
        """Every legal path through STD1 (equivalence class: valid transitions)."""
        paths = [
            (["activate"],                        PermitStatus.ACTIVE),
            (["cancel"],                          PermitStatus.CANCELLED),   # from Pending
            (["activate", "cancel"],              PermitStatus.CANCELLED),
            (["activate", "suspend"],             PermitStatus.SUSPENDED),
            (["activate", "suspend", "restore"],  PermitStatus.ACTIVE),
            (["activate", "expire"],              PermitStatus.EXPIRED),
            (["activate", "suspend", "expire"],   PermitStatus.EXPIRED),
        ]
        for steps, expected in paths:
            with self.subTest(" -> ".join(steps)):
                permit = make_permit()                       # Arrange
                for step in steps:                           # Act
                    getattr(permit, step)()
                self.assertEqual(expected, permit.status)    # Assert

    def test_illegal_transitions_raise(self):
        """Equivalence class: invalid transitions must be rejected, not ignored."""
        self.permit.activate()
        with self.subTest("activate twice"):
            with self.assertRaises(InvalidTransition):
                self.permit.activate()
        self.permit.cancel()
        with self.subTest("cancel twice"):
            with self.assertRaises(InvalidTransition):
                self.permit.cancel()
        with self.subTest("renew a cancelled permit"):
            with self.assertRaises(InvalidTransition):
                self.permit.renew(date(2027, 1, 1), datetime(2026, 5, 25))


class PermitPaymentTimeoutBoundaryTests(unittest.TestCase):
    """BR-04: unpaid requests are cancelled after 48 h. Boundary: 47:59 / 48:00 / 48:01."""

    def test_timeout_boundaries(self):
        requested = datetime(2026, 1, 1, 8, 0, 0)
        p = make_permit(requested_at=requested)
        rows = [
            (timedelta(hours=0),                          False),
            (timedelta(hours=47, minutes=59, seconds=59), False),   # just below
            (timedelta(hours=48),                         True),    # exactly on the edge
            (timedelta(hours=48, seconds=1),              True),    # just above
            (timedelta(days=30),                          True),
        ]
        for delta, expected in rows:
            with self.subTest(f"+{delta}"):
                self.assertEqual(expected, p.is_pending_timed_out(requested + delta))

    def test_active_permit_never_times_out(self):
        p = make_permit()
        p.activate()
        self.assertFalse(p.is_pending_timed_out(datetime(2030, 1, 1)))


class PermitRenewalWindowBoundaryTests(unittest.TestCase):
    """BR-05: renewable in the last 14 days. Boundary values 13 / 14 / 15."""

    END = date(2026, 6, 30)

    def test_window_boundaries(self):
        rows = [(30, False), (16, False), (15, False), (14, True), (13, True), (1, True), (0, True)]
        for days_left, allowed in rows:
            with self.subTest(f"{days_left} days left"):
                p = make_permit(end_date=self.END)
                p.activate()
                now = datetime.combine(self.END - timedelta(days=days_left), datetime.min.time())
                if allowed:
                    p.renew(self.END + timedelta(days=120), now)
                    self.assertEqual(self.END + timedelta(days=120), p.end_date)
                else:
                    with self.assertRaises(RenewalWindowClosed):
                        p.renew(self.END + timedelta(days=120), now)
                    self.assertEqual(self.END, p.end_date)        # unchanged on failure

    def test_new_end_date_must_move_forward(self):
        p = make_permit(end_date=self.END)
        p.activate()
        with self.assertRaises(InvalidTransition):
            p.renew(self.END, datetime(2026, 6, 25))


class PermitGraceAndValidityTests(unittest.TestCase):
    """BR-07: 15-minute grace after the end of the end date."""

    def setUp(self):
        self.permit = make_permit(end_date=date(2026, 3, 10))
        self.permit.activate()

    def test_grace_boundaries(self):
        midnight = datetime(2026, 3, 11, 0, 0, 0)       # end of the end date
        rows = [
            (timedelta(minutes=0),                  False),
            (timedelta(minutes=14, seconds=59),     False),
            (timedelta(minutes=15),                 True),
            (timedelta(hours=2),                    True),
        ]
        for delta, past in rows:
            with self.subTest(f"midnight +{delta}"):
                self.assertEqual(past, self.permit.is_past_grace(midnight + delta))

    def test_validity_equivalence_classes(self):
        end = date(2026, 3, 10)
        rows = [
            ("right zone, before end",  "Z1", datetime(2026, 3, 9, 12), True),
            ("right zone, on end date", "Z1", datetime(2026, 3, 10, 23, 59), True),
            ("right zone, after end",   "Z1", datetime(2026, 3, 11, 0, 1), False),
            ("wrong zone",              "Z9", datetime(2026, 3, 9, 12), False),
        ]
        for name, zone, now, expected in rows:
            with self.subTest(name):
                self.assertEqual(expected, self.permit.is_valid_for(zone, now))

    def test_suspended_permit_is_not_valid(self):
        self.permit.suspend()
        self.assertFalse(self.permit.is_valid_for("Z1", datetime(2026, 3, 9, 12)))


if __name__ == "__main__":
    unittest.main()
