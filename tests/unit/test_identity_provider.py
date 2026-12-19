"""UNIT - FakeIdentityProvider must never keep a plain-text password (NFR security)."""
import unittest

from scppms.external import FakeIdentityProvider
from scppms.models import Student


class PasswordStorageTests(unittest.TestCase):

    def setUp(self):
        self.idp = FakeIdentityProvider()
        self.user = Student("S9", "Nour", "nour@cu.edu.eg", "Science")
        self.idp.register(self.user, "correct horse")

    def test_the_stored_value_is_not_the_password(self):
        stored = self.idp._directory["S9"][0]
        self.assertNotIn("correct horse", stored)
        self.assertTrue(stored.startswith("pbkdf2_sha256$"))

    def test_right_password_authenticates_and_wrong_one_does_not(self):
        self.assertIs(self.user, self.idp.authenticate("S9", "correct horse"))
        self.assertIsNone(self.idp.authenticate("S9", "correct horsE"))
        self.assertIsNone(self.idp.authenticate("S9", ""))
        self.assertIsNone(self.idp.authenticate("nobody", "correct horse"))

    def test_two_users_with_the_same_password_get_different_hashes(self):
        self.idp.register(Student("S10", "Omar", "o@cu.edu.eg", "Science"), "correct horse")
        self.assertNotEqual(self.idp._directory["S9"][0], self.idp._directory["S10"][0])

    def test_restore_keeps_an_existing_hash_so_a_reload_does_not_hash_twice(self):
        stored = self.idp._directory["S9"][0]
        other = FakeIdentityProvider()
        other.restore(Student("S9", "Nour", "nour@cu.edu.eg", "Science"), stored)
        self.assertEqual(stored, other._directory["S9"][0])
        self.assertIsNotNone(other.authenticate("S9", "correct horse"))

    def test_restore_upgrades_a_legacy_plain_text_password(self):
        """Databases created before this change hold plain text; loading them hashes it."""
        other = FakeIdentityProvider()
        other.restore(Student("S1", "Old", "old@cu.edu.eg", "Science"), "S1")
        self.assertTrue(other._directory["S1"][0].startswith("pbkdf2_sha256$"))
        self.assertIsNotNone(other.authenticate("S1", "S1"))

    def test_lookups_for_registration(self):
        self.assertTrue(self.idp.id_taken("s9"))                  # case-insensitive
        self.assertTrue(self.idp.email_taken("NOUR@cu.edu.eg"))
        self.assertFalse(self.idp.id_taken("S77"))


if __name__ == "__main__":
    unittest.main()
