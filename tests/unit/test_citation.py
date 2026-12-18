"""UNIT LEVEL - Citation (STD2), fine table (BR-09), appeal window (BR-10/11)."""
import unittest
from datetime import date, datetime, timedelta

from scppms.enums import CitationStatus, ViolationCode
from scppms.models.citation import Citation
from scppms.models.permit import InvalidTransition

ISSUED = datetime(2026, 1, 1, 8, 0, 0)


def make_citation(code=ViolationCode.V02, photos=("p.jpg",)):
    return Citation(None, "PLT1", code, ISSUED, "gps", list(photos), "P1")


class CitationTests(unittest.TestCase):

    def setUp(self):
        self.citation = make_citation()

    def test_fine_amount_per_violation_code(self):
        """BR-09 table: one subTest per row == @CsvSource."""
        table = {"V01": 200, "V02": 100, "V03": 100, "V04": 300, "V05": 100, "V06": 300}
        for code, fine in table.items():
            with self.subTest(code):
                self.assertEqual(float(fine), make_citation(ViolationCode(code)).fine_amount)

    def test_requires_at_least_one_photo(self):
        for photos in ([], ()):
            with self.subTest(repr(photos)):
                with self.assertRaises(ValueError):
                    make_citation(photos=photos)

    def test_new_citation_state_and_due_date(self):
        self.assertEqual(CitationStatus.ISSUED, self.citation.status)
        self.assertEqual(date(2026, 1, 15), self.citation.due_date)

    def test_appeal_window_boundaries(self):
        """BR-10: appeal within 14 days of issue. Boundary: day 14 ok, +1 s late."""
        rows = [
            (timedelta(0),                  True),
            (timedelta(days=13),            True),
            (timedelta(days=14),            True),     # on the edge
            (timedelta(days=14, seconds=1), False),    # just past
            (timedelta(days=15),            False),
        ]
        for delta, ok in rows:
            with self.subTest(f"+{delta}"):
                self.assertEqual(ok, make_citation().can_appeal(ISSUED + delta))

    def test_appeal_then_dismissed_cancels_fine(self):
        self.citation.open_appeal(ISSUED + timedelta(days=3))
        self.assertEqual(CitationStatus.UNDER_APPEAL, self.citation.status)
        self.citation.apply_decision(upheld=False, now=ISSUED + timedelta(days=5))
        self.assertEqual(CitationStatus.DISMISSED, self.citation.status)

    def test_appeal_upheld_gives_seven_days_to_pay(self):
        """BR-11: upheld -> due date = decision date + 7 days, back to Issued."""
        self.citation.open_appeal(ISSUED + timedelta(days=5))
        self.citation.apply_decision(upheld=True, now=datetime(2026, 1, 10, 9, 0))
        self.assertEqual(CitationStatus.ISSUED, self.citation.status)
        self.assertEqual(date(2026, 1, 17), self.citation.due_date)

    def test_decision_without_appeal_is_illegal(self):
        with self.assertRaises(InvalidTransition):
            self.citation.apply_decision(upheld=True, now=ISSUED)

    def test_overdue_boundary(self):
        """BR-10: overdue the day AFTER the due date (due 15 Jan)."""
        rows = [
            (datetime(2026, 1, 14, 23, 59), False),
            (datetime(2026, 1, 15, 23, 59), False),    # still the due date
            (datetime(2026, 1, 16, 0, 0),   True),
        ]
        for now, expected in rows:
            with self.subTest(str(now)):
                c = make_citation()
                self.assertEqual(expected, c.mark_overdue_if_due(now))
                self.assertEqual(CitationStatus.OVERDUE if expected else CitationStatus.ISSUED, c.status)

    def test_overdue_is_not_reapplied(self):
        self.citation.mark_overdue_if_due(datetime(2026, 2, 1))
        self.assertFalse(self.citation.mark_overdue_if_due(datetime(2026, 2, 2)))

    def test_paid_from_issued_or_overdue_only(self):
        with self.subTest("from Issued"):
            c = make_citation(); c.mark_paid("pay1")
            self.assertEqual(CitationStatus.PAID, c.status)
        with self.subTest("from Overdue"):
            c = make_citation(); c.mark_overdue_if_due(datetime(2026, 2, 1)); c.mark_paid("pay1")
            self.assertEqual(CitationStatus.PAID, c.status)
        with self.subTest("paying twice is illegal"):
            with self.assertRaises(InvalidTransition):
                c.mark_paid("pay2")
        with self.subTest("cannot pay while Under Appeal"):
            c = make_citation(); c.open_appeal(ISSUED)
            with self.assertRaises(InvalidTransition):
                c.mark_paid("pay3")


if __name__ == "__main__":
    unittest.main()
