"""SYSTEM LEVEL - the whole application, driven through the real CLI.

Lecture mapping (slide 4): System level = "open the app, log in, add an
item, pay" (Selenium drives a browser; here we script the terminal).
This is black-box testing (slide 5): we only type input and read output.
"""
import contextlib
import io
import os
import tempfile
import unittest
from unittest import mock

from scppms import cli
from scppms.clock import OffsetClock


def run_cli(*lines, db_path, clock=None):
    """Feed `lines` to input() and return everything printed."""
    feed = iter(lines)
    out = io.StringIO()
    with mock.patch("builtins.input", lambda prompt="": next(feed)), contextlib.redirect_stdout(out):
        cli.main(db_path, clock)
    return out.getvalue()


class CliSystemTests(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = os.path.join(self.tmp.name, "t.db")

    def tearDown(self):
        self.tmp.cleanup()

    # ---- AT-01 / AT-02 (RBAC in the view) ----
    def test_student_menu_has_no_staff_or_admin_functions(self):
        out = run_cli("S001", "S001", "0", "q", db_path=self.db)
        self.assertIn("Welcome, Sara Ahmed (STUDENT)", out)
        self.assertIn("Apply for permit", out)
        for forbidden in ("Issue citation", "Emergency gate override", "Decide appeal", "Look up plate"):
            with self.subTest(forbidden):
                self.assertNotIn(forbidden, out)

    def test_admin_menu_offers_override_but_not_student_functions(self):
        out = run_cli("A001", "A001", "0", "q", db_path=self.db)
        self.assertIn("Emergency gate override", out)
        self.assertNotIn("Apply for permit", out)

    def test_wrong_password_shows_failure_and_no_menu(self):
        out = run_cli("S001", "WRONG", "q", db_path=self.db)
        self.assertIn("Login failed.", out)
        self.assertNotIn("Menu - ", out)

    # ---- end-to-end user journeys ----
    def test_student_applies_for_permit_and_gets_in(self):
        """Log in, apply for a permit, log out; then the gate admits the car."""
        out = run_cli(
            "S001", "S001",
            "2", "STUDENT_SEMESTER", "Z-STU",     # apply (seed car CAI1234 exists)
            "3",                                   # view my permits
            "0",
            "",                                    # blank user -> gate simulator
            "1", "G-STU-IN", "CAI1234", "0",       # simulate plate at gate
            "q", db_path=self.db)
        self.assertIn("is now ACTIVE", out)
        self.assertIn("STUDENT_SEMESTER | ACTIVE", out)
        self.assertIn("GRANTED", out)

    def test_gate_denies_car_without_permit(self):
        out = run_cli("", "1", "G-STU-IN", "CAI1234", "0", "q", db_path=self.db)
        self.assertIn("DENIED (No valid permit)", out)

    def test_register_duplicate_plate_shows_message(self):
        out = run_cli("T001", "T001", "1", "CAI1234", "Kia", "Rio", "Red", "0", "q", db_path=self.db)
        self.assertIn("Plate already registered", out)

    def test_officer_issues_citation_then_owner_sees_it(self):
        out = run_cli(
            "P001", "P001", "2", "CAI5678", "V02", "30N,31E", "p1.jpg", "0",
            "S002", "S002", "8", "0",
            "q", db_path=self.db)
        self.assertIn("fine 100.0 EGP", out)
        self.assertIn("V02 | 100.0 EGP | ISSUED", out)

    def test_data_persists_between_runs(self):
        """Two separate application runs share the SQLite file."""
        run_cli("S001", "S001", "2", "STUDENT_SEMESTER", "Z-STU", "0", "q", db_path=self.db)
        out = run_cli("S001", "S001", "3", "0", "q", db_path=self.db)       # brand new process state
        self.assertIn("STUDENT_SEMESTER | ACTIVE", out)

    # ---- AT-10, AT-21 through the view ----
    def test_citation_without_photo_is_blocked(self):
        out = run_cli("P001", "P001", "2", "CAI5678", "V02", "gps", "", "0", "q", db_path=self.db)
        self.assertIn("At least one photo is required", out)

    def test_override_rules_through_the_menu(self):
        out = run_cli("A001", "A001", "5", "G-STU-IN", "", "5", "G-STU-IN", "Fire drill", "0", "q",
                      db_path=self.db)
        self.assertIn("override reason is required", out.lower())
        self.assertIn("Gate opened (override logged).", out)

    def test_peo_cannot_see_override_but_police_can(self):
        peo = run_cli("P001", "P001", "0", "q", db_path=self.db)
        police = run_cli("K001", "K001", "0", "q", db_path=self.db)
        self.assertNotIn("Emergency gate override", peo)
        self.assertIn("Emergency gate override", police)

    # ---- AT-20: exported files really exist and are valid ----
    def test_admin_exports_csv_and_pdf(self):
        csv_path = os.path.join(self.tmp.name, "r.csv")
        pdf_path = os.path.join(self.tmp.name, "r.pdf")
        run_cli("A001", "A001",
                "6", "occupancy", "csv", csv_path,
                "6", "occupancy", "pdf", pdf_path,
                "0", "q", db_path=self.db)
        with open(csv_path, encoding="utf-8") as f:
            self.assertIn("L-STU-1", f.read())
        with open(pdf_path, "rb") as f:
            self.assertTrue(f.read(5) == b"%PDF-")

    # ---- AT-06 / AT-15 with the demo time machine (SCPPMS_DEMO) ----
    def test_unpaid_request_is_cancelled_after_48_hours_via_time_machine(self):
        clock = OffsetClock()
        out = run_cli("f", "S001", "S001", "2", "STUDENT_SEMESTER", "Z-STU", "3", "0",
                      "t", "2", "0", "0",                   # advance 2 days
                      "S001", "S001", "3", "0", "q", db_path=self.db, clock=clock)
        self.assertIn("PENDING_PAYMENT", out)
        self.assertIn("CANCELLED", out)

    def test_invalid_menu_choice_does_not_crash(self):
        out = run_cli("S001", "S001", "99", "0", "q", db_path=self.db)
        self.assertIn("Unknown option.", out)
        self.assertIn("Goodbye.", out)

    def test_invalid_permit_type_does_not_crash(self):
        out = run_cli("S001", "S001", "2", "NOPE", "Z-STU", "0", "q", db_path=self.db)
        self.assertIn("Not found / invalid input", out)
        self.assertIn("Goodbye.", out)


if __name__ == "__main__":
    unittest.main()
