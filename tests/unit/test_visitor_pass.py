"""UNIT LEVEL - VisitorPass (STD3) and the dynamic QR code (FR4/FR11)."""
import unittest
from datetime import date, datetime, timedelta

from scppms.enums import PassStatus
from scppms.models.visitor_pass import QR_WINDOW_SECONDS, VisitorPass


class VisitorPassTests(unittest.TestCase):

    def setUp(self):
        self.vp = VisitorPass(None, "U1", "Guest", "0100", "PLT1", date(2026, 1, 1))
        self.vp.approve()
        # aligned to the start of a 30 s window so the boundary maths is exact
        epoch_aligned = (int(datetime(2026, 1, 1, 10, 0, 0).timestamp()) // 30) * 30
        self.t0 = datetime.fromtimestamp(epoch_aligned)

    def test_qr_window_constant(self):
        self.assertEqual(30, QR_WINDOW_SECONDS)

    def test_same_window_same_code_next_window_new_code(self):
        """Boundary values: +0 s, +29 s (same window), +30 s (next window)."""
        base = self.vp.generate_qr(self.t0)
        rows = [(0, True), (29, True), (30, False), (60, False)]
        for secs, same in rows:
            with self.subTest(f"+{secs}s"):
                code = self.vp.generate_qr(self.t0 + timedelta(seconds=secs))
                self.assertEqual(same, code == base)

    def test_old_code_rejected_new_code_accepted(self):
        old = self.vp.generate_qr(self.t0)
        later = self.t0 + timedelta(seconds=30)
        self.assertTrue(self.vp.validate_qr(old, self.t0))
        self.assertFalse(self.vp.validate_qr(old, later))
        self.assertTrue(self.vp.validate_qr(self.vp.generate_qr(later), later))

    def test_malformed_and_forged_codes_rejected(self):
        """Equivalence classes of invalid tokens: garbage, empty, wrong signature, other pass."""
        good = self.vp.generate_qr(self.t0)
        pass_id, bucket, _sig = good.split(".")
        other = VisitorPass(None, "U1", "Other", "0101", "PLT2", date(2026, 1, 1))
        other.approve()
        bad = {
            "garbage": "not-a-token",
            "empty": "",
            "wrong signature": f"{pass_id}.{bucket}.0000000000000000",
            "non-numeric window": f"{pass_id}.xx.abcd",
            "other pass's code": other.generate_qr(self.t0),
        }
        for name, token in bad.items():
            with self.subTest(name):
                self.assertFalse(self.vp.validate_qr(token, self.t0))

    def test_only_approved_pass_validates(self):
        token = self.vp.generate_qr(self.t0)
        for method, status in [("mark_used", PassStatus.USED), ("cancel", PassStatus.CANCELLED),
                               ("reject", PassStatus.REJECTED)]:
            with self.subTest(status.value):
                vp = VisitorPass(self.vp.pass_id, "U1", "Guest", "0100", "PLT1",
                                 date(2026, 1, 1), secret_key=self.vp.secret_key)
                vp.approve()
                getattr(vp, method)()
                self.assertFalse(vp.validate_qr(token, self.t0))

    def test_expires_the_day_after_visit_date(self):
        rows = [(datetime(2026, 1, 1, 23, 59), False), (datetime(2026, 1, 2, 0, 0), True)]
        for now, expired in rows:
            with self.subTest(str(now)):
                self.assertEqual(expired, self.vp.is_expired(now))

    def test_mark_expired_only_when_approved(self):
        self.assertTrue(self.vp.mark_expired_if_due(datetime(2026, 1, 2)))
        self.assertEqual(PassStatus.EXPIRED, self.vp.status)
        self.assertFalse(self.vp.mark_expired_if_due(datetime(2026, 1, 3)))


if __name__ == "__main__":
    unittest.main()
