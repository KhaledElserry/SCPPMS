"""INTEGRATION LEVEL - SQLite persistence (rubric item 3: Data Management).

Save a populated world, reload it into a brand-new Store, and check that
objects *and* their state-machine states survive the round trip.
"""
import os
import tempfile
import unittest

from scppms.enums import CitationStatus, PassStatus, PermitStatus, PermitType, ViolationCode
from scppms.persistence import SqliteRepository

from tests.support import build_world


class SqliteRoundTripTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):                               # == @BeforeAll (runs once)
        cls.tmpdir = tempfile.TemporaryDirectory()

    @classmethod
    def tearDownClass(cls):                            # == @AfterAll
        cls.tmpdir.cleanup()

    def setUp(self):                                   # == @BeforeEach
        self.db = os.path.join(self.tmpdir.name, f"{self.id().split('.')[-1]}.db")
        self.w = build_world()
        self.repo = SqliteRepository(self.db)

    def tearDown(self):                                # == @AfterEach
        self.repo.close()

    def _round_trip(self):
        self.repo.save(self.w.store)
        self.repo.close()
        self.repo = SqliteRepository(self.db)
        return self.repo.load()

    def test_users_vehicles_and_login_survive(self):
        loaded = self._round_trip()
        self.assertEqual("Sara Ahmed", loaded.identity.authenticate("S001", "pw").name)
        self.assertEqual("CAI1111", loaded.vehicle_for_user("S001").plate_number)

    def test_passwords_are_stored_hashed_and_still_work_after_reload(self):
        import sqlite3
        loaded = self._round_trip()
        stored = [r[0] for r in sqlite3.connect(self.db).execute("SELECT password FROM users")]
        self.assertTrue(stored and all(v.startswith("pbkdf2_sha256$") for v in stored))
        self.assertIsNone(loaded.identity.authenticate("S001", "wrong"))
        self.assertIsNotNone(loaded.identity.authenticate("S001", "pw"))
        self.repo.save(loaded)                                      # a second save must not hash the hash
        self.repo.close(); self.repo = SqliteRepository(self.db)
        self.assertIsNotNone(self.repo.load().identity.authenticate("S001", "pw"))

    def test_a_database_with_plain_text_passwords_is_upgraded_on_load(self):
        import sqlite3
        self.repo.save(self.w.store); self.repo.close()
        con = sqlite3.connect(self.db); con.execute("UPDATE users SET password = 'old-plain'"); con.commit(); con.close()
        self.repo = SqliteRepository(self.db)
        loaded = self.repo.load()
        self.assertIsNotNone(loaded.identity.authenticate("S001", "old-plain"))
        self.repo.save(loaded)
        self.assertTrue(sqlite3.connect(self.db).execute("SELECT password FROM users").fetchone()[0].startswith("pbkdf2_sha256$"))

    def test_a_self_registered_account_and_its_slot_survive_a_restart(self):
        self.w.accounts.register_account("STUDENT", "20261234", "Nour", "n@cu.edu.eg", "s3cret-pass", "Computers")
        self.w.vehicles.register_vehicle("20261234", "NEW777", "", "", "")
        self.w.permits.apply_for_permit("20261234", PermitType.STUDENT_SEMESTER, "Z-STU")
        self.w.access.check_plate("NEW777", "G-STU-IN")
        loaded = self._round_trip()
        self.assertIsNotNone(loaded.identity.authenticate("20261234", "s3cret-pass"))
        from scppms.controllers import AccessController
        self.assertEqual(("L-STU-1", 1), AccessController(loaded, self.w.clock).slot_of("NEW777"))

    def test_permit_state_and_dates_survive(self):
        permit = self.w.permits.apply_for_permit("S001", PermitType.STUDENT_SEMESTER, "Z-STU")
        loaded = self._round_trip()
        again = loaded.get_permit(permit.permit_id)
        self.assertEqual(PermitStatus.ACTIVE, again.status)
        self.assertEqual(permit.end_date, again.end_date)
        self.assertIs(again, loaded.get_vehicle("CAI1111").get_active_permit())

    def test_citations_appeals_and_overdue_state_survive(self):
        c = self.w.citations.issue_citation("CAI2222", ViolationCode.V02, "gps", ["p.jpg"], "P001")
        appeal = self.w.citations.submit_appeal(c.citation_id, "reason")
        loaded = self._round_trip()
        self.assertEqual(CitationStatus.UNDER_APPEAL, loaded.citations[c.citation_id].status)
        self.assertEqual("reason", loaded.appeals[appeal.appeal_id].reason)

    def test_lot_occupancy_survives(self):
        self.w.permits.apply_for_permit("S001", PermitType.STUDENT_SEMESTER, "Z-STU")
        self.w.access.check_plate("CAI1111", "G-STU-IN")
        loaded = self._round_trip()
        self.assertEqual(1, loaded.lots["L-STU-1"].get_occupancy())

    def test_visitor_pass_and_qr_secret_survive(self):
        vp = self.w.visitor_passes.request_pass("S001", "G", "0100", "V1", self.w.clock.now().date())
        token = vp.generate_qr(self.w.clock.now())
        loaded = self._round_trip()
        again = loaded.visitor_passes[vp.pass_id]
        self.assertEqual(PassStatus.APPROVED, again.status)
        self.assertTrue(again.validate_qr(token, self.w.clock.now()))   # same secret key

    def test_access_log_survives(self):
        self.w.access.check_plate("ZZZ", "G-STU-IN")
        loaded = self._round_trip()
        self.assertEqual(1, len(loaded.access_events))
        self.assertFalse(loaded.access_events[0].granted)

    def test_anti_passback_survives_a_restart(self):
        """A car that is inside when the system restarts must still be
        refused a second entry (BR-08) - the rule may not depend on RAM."""
        from scppms.controllers import AccessController
        from scppms.enums import PermitType
        self.w.permits.apply_for_permit("S001", PermitType.STUDENT_SEMESTER, "Z-STU")
        self.assertTrue(self.w.access.check_plate("CAI1111", "G-STU-IN").granted)
        loaded = self._round_trip()
        access_after_restart = AccessController(loaded, self.w.clock)      # brand-new controller
        again = access_after_restart.check_plate("CAI1111", "G-STU-IN")
        self.assertFalse(again.granted)
        self.assertIn("already inside", again.reason.lower())

    def test_saving_twice_does_not_duplicate_rows(self):
        self.w.permits.apply_for_permit("S001", PermitType.STUDENT_SEMESTER, "Z-STU")
        self.repo.save(self.w.store)
        loaded = self._round_trip()
        self.assertEqual(1, len(loaded.permits))


if __name__ == "__main__":
    unittest.main()
