"""UNIT LEVEL - ParkingLot occupancy (BR-13) and Vehicle Tow-Eligible rule (BR-12)."""
import unittest
from datetime import datetime

from scppms.enums import CitationStatus, ViolationCode
from scppms.models import Vehicle
from scppms.models.citation import Citation
from scppms.models.lot import ParkingLot


class ParkingLotTests(unittest.TestCase):

    def setUp(self):
        self.lot = ParkingLot("L1", "Lot 1", capacity=3, zone_id="Z1")

    def test_new_lot_is_empty_not_full(self):
        self.assertEqual(0, self.lot.get_occupancy())
        self.assertEqual(3, self.lot.get_free_spaces())
        self.assertFalse(self.lot.is_full())

    def test_full_boundary_capacity_minus_one_equals_over(self):
        """Boundary values: capacity-1 (not full), capacity (full)."""
        for _ in range(2):
            self.lot.record_entry()
        self.assertFalse(self.lot.is_full())
        self.lot.record_entry()
        self.assertTrue(self.lot.is_full())
        self.assertEqual(0, self.lot.get_free_spaces())

    def test_exit_frees_a_space(self):
        for _ in range(3):
            self.lot.record_entry()
        self.lot.record_exit()
        self.assertFalse(self.lot.is_full())
        self.assertEqual(1, self.lot.get_free_spaces())

    def test_exit_from_empty_lot_never_goes_negative(self):
        """Found by a boundary test (TDD story in TESTING.md): an exit
        recorded while the lot is empty used to give occupancy -1 and
        therefore 'free spaces = capacity + 1'."""
        self.lot.record_exit()
        self.assertEqual(0, self.lot.get_occupancy())
        self.assertEqual(3, self.lot.get_free_spaces())
        self.lot.record_entry()
        self.assertEqual(1, self.lot.get_occupancy())     # not 0 (the stray exit must not be 'banked')


def overdue_citation():
    c = Citation(None, "PLT1", ViolationCode.V01, datetime(2026, 1, 1), "gps", ["p.jpg"], "P1")
    c.mark_overdue_if_due(datetime(2026, 3, 1))
    assert c.status == CitationStatus.OVERDUE
    return c


class VehicleTowEligibleTests(unittest.TestCase):

    def setUp(self):
        self.vehicle = Vehicle("PLT1", "U1")

    def test_tow_eligible_equivalence_classes(self):
        """BR-12 -> classes: 0..2 overdue = not eligible, 3+ = eligible. Boundary 2 / 3."""
        for count, expected in [(0, False), (1, False), (2, False), (3, True), (4, True)]:
            with self.subTest(f"{count} overdue"):
                v = Vehicle("PLT1", "U1")
                for _ in range(count):
                    v.add_citation(overdue_citation())
                self.assertEqual(expected, v.is_tow_eligible())

    def test_only_overdue_citations_count(self):
        for _ in range(3):
            self.vehicle.add_citation(Citation(None, "PLT1", ViolationCode.V01, datetime(2026, 1, 1),
                                               "gps", ["p.jpg"], "P1"))         # still Issued
        self.assertEqual(0, self.vehicle.count_overdue_citations())
        self.assertFalse(self.vehicle.is_tow_eligible())

    def test_collections_are_defensive_copies(self):
        """Encapsulation: mutating the returned list must not change the vehicle."""
        self.vehicle.permits.append("junk")
        self.vehicle.citations.append("junk")
        self.assertEqual([], self.vehicle.permits)
        self.assertEqual([], self.vehicle.citations)


if __name__ == "__main__":
    unittest.main()
