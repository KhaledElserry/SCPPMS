"""INTEGRATION LEVEL - controllers + models working together.

Lecture mapping (slide 11, Mockito):
    mock(EmailService.class)      ->  unittest.mock.Mock(spec=Notifier)
    verify(email).sendReceipt(42) ->  notifier.send.assert_called_once_with(...)
    verify(email, never())        ->  notifier.send.assert_not_called()
No real e-mail/SMS/payment is used, so the tests stay fast and repeatable.
"""
import unittest
from unittest.mock import Mock

from scppms.controllers import CitationController, PermitController
from scppms.enums import PermitStatus, PermitType, ViolationCode
from scppms.exceptions import PaymentFailed, ZoneNotAllowed
from scppms.external import Notifier, PaymentGateway

from tests.support import build_store
from scppms.clock import FakeClock


class PermitControllerWithMocksTests(unittest.TestCase):

    def setUp(self):
        self.store = build_store()
        self.clock = FakeClock()
        self.gateway = Mock(spec=PaymentGateway)
        self.notifier = Mock(spec=Notifier)
        self.permits = PermitController(self.store, self.clock, self.gateway, self.notifier)

    def test_successful_payment_charges_exactly_once_and_notifies(self):
        self.gateway.charge.return_value = (True, "GW-1")
        permit = self.permits.apply_for_permit("S001", PermitType.STUDENT_SEMESTER, "Z-STU")
        self.gateway.charge.assert_called_once_with(500.0, permit.permit_id)         # verify
        self.notifier.send.assert_called_once()
        self.assertEqual("S001", self.notifier.send.call_args.args[0])
        self.assertEqual(PermitStatus.ACTIVE, permit.status)

    def test_student_cannot_buy_a_permit_for_the_staff_zone(self):
        """Found while building the web UI: the CLI let a student pick any zone ID."""
        with self.assertRaises(ZoneNotAllowed):
            self.permits.apply_for_permit("S001", PermitType.STUDENT_SEMESTER, "Z-STF")
        self.gateway.charge.assert_not_called()                  # refused before any money moves

    def test_unknown_zone_is_refused_before_charging(self):
        with self.assertRaises(ZoneNotAllowed):
            self.permits.apply_for_permit("S001", PermitType.STUDENT_SEMESTER, "Z-NOPE")
        self.gateway.charge.assert_not_called()

    def test_staff_can_buy_a_permit_for_the_staff_zone(self):
        self.gateway.charge.return_value = (True, "GW-2")
        permit = self.permits.apply_for_permit("T001", PermitType.STAFF_ANNUAL, "Z-STF")
        self.assertEqual("Z-STF", permit.zone_id)

    def test_failed_payment_does_not_notify_activation_and_keeps_pending(self):
        self.gateway.charge.return_value = (False, "")
        with self.assertRaises(PaymentFailed):
            self.permits.apply_for_permit("S001", PermitType.STUDENT_SEMESTER, "Z-STU")
        self.notifier.send.assert_not_called()                                       # verify never
        pending = self.store.get_vehicle("CAI1111").get_pending_permit()
        self.assertEqual(PermitStatus.PENDING_PAYMENT, pending.status)

    def test_gateway_is_not_called_when_the_request_is_invalid(self):
        """No vehicle -> rejected before any money could move."""
        from scppms.exceptions import NoVehicleRegistered
        with self.assertRaises(NoVehicleRegistered):
            self.permits.apply_for_permit("S003", PermitType.STUDENT_SEMESTER, "Z-STU")
        self.gateway.charge.assert_not_called()

    def test_refused_renewal_is_never_charged(self):
        from scppms.exceptions import RenewalWindowClosed
        self.gateway.charge.return_value = (True, "GW-1")
        permit = self.permits.apply_for_permit("S001", PermitType.STUDENT_SEMESTER, "Z-STU")
        self.gateway.charge.reset_mock()
        with self.assertRaises(RenewalWindowClosed):
            self.permits.renew_permit(permit.permit_id)         # 120 days left
        self.gateway.charge.assert_not_called()

    def test_failed_renewal_payment_leaves_end_date_unchanged(self):
        self.gateway.charge.return_value = (True, "GW-1")
        permit = self.permits.apply_for_permit("S001", PermitType.STUDENT_SEMESTER, "Z-STU")
        old_end = permit.end_date
        self.clock.advance(days=110)                            # 10 days left -> allowed
        self.gateway.charge.return_value = (False, "")
        with self.assertRaises(PaymentFailed):
            self.permits.renew_permit(permit.permit_id)
        self.assertEqual(old_end, permit.end_date)


class CitationControllerWithMocksTests(unittest.TestCase):

    def setUp(self):
        self.store = build_store()
        self.clock = FakeClock()
        self.gateway = Mock(spec=PaymentGateway)
        self.notifier = Mock(spec=Notifier)
        self.citations = CitationController(self.store, self.clock, self.gateway, self.notifier)

    def test_issue_notifies_the_owner_once(self):
        self.citations.issue_citation("CAI2222", ViolationCode.V02, "gps", ["p.jpg"], "P001")
        self.notifier.send.assert_called_once()
        self.assertEqual("S002", self.notifier.send.call_args.args[0])

    def test_failed_fine_payment_keeps_citation_unpaid(self):
        self.gateway.charge.return_value = (False, "")
        c = self.citations.issue_citation("CAI2222", ViolationCode.V02, "gps", ["p.jpg"], "P001")
        with self.assertRaises(ValueError):
            self.citations.pay_fine(c.citation_id)
        self.assertEqual("ISSUED", c.status.value)

    def test_cannot_pay_while_under_appeal(self):
        c = self.citations.issue_citation("CAI2222", ViolationCode.V02, "gps", ["p.jpg"], "P001")
        self.citations.submit_appeal(c.citation_id, "reason")
        with self.assertRaises(ValueError):
            self.citations.pay_fine(c.citation_id)
        self.gateway.charge.assert_not_called()

    def test_second_appeal_for_same_citation_is_rejected(self):
        from scppms.exceptions import AppealAlreadyExists
        c = self.citations.issue_citation("CAI2222", ViolationCode.V02, "gps", ["p.jpg"], "P001")
        self.citations.submit_appeal(c.citation_id, "first")
        with self.assertRaises(AppealAlreadyExists):
            self.citations.submit_appeal(c.citation_id, "second")

    def test_valid_permit_blocks_permit_related_citation_but_not_fire_lane(self):
        """UC-03 alt-flow 2a: V01 excused by a valid permit; V06 is independent."""
        self.gateway.charge.return_value = (True, "GW")
        permits = PermitController(self.store, self.clock, self.gateway, self.notifier)
        permits.apply_for_permit("S001", PermitType.STUDENT_SEMESTER, "Z-STU")
        with self.subTest("V01 refused"):
            with self.assertRaises(ValueError):
                self.citations.issue_citation("CAI1111", ViolationCode.V01, "gps", ["p.jpg"], "P001")
        with self.subTest("V06 allowed"):
            c = self.citations.issue_citation("CAI1111", ViolationCode.V06, "gps", ["p.jpg"], "P001")
            self.assertEqual(300.0, c.fine_amount)


if __name__ == "__main__":
    unittest.main()
