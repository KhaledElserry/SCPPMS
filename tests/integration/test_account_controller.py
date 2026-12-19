"""INTEGRATION - AccountController: self-service sign-up (FR1 in the prototype).

Only Student, Staff and Visitor can create their own account. Admin, officers
and finance are provisioned by the university, never by a web form.
"""
import unittest

from scppms.controllers import AccountController
from scppms.enums import Role
from scppms.exceptions import AccountAlreadyExists, RoleNotAllowed

from tests.support import SilentNotifier, build_store


class AccountRegistrationTests(unittest.TestCase):

    def setUp(self):
        self.store = build_store()
        self.notifier = SilentNotifier()
        self.accounts = AccountController(self.store, self.notifier)

    def register(self, **over):
        data = dict(role="STUDENT", user_id="20261234", name="Nour Adel", email="nour@cu.edu.eg",
                    password="s3cret-pass", group="Computers & AI")
        data.update(over)
        return self.accounts.register_account(**data)

    def test_a_new_student_can_sign_in_straight_away(self):
        user = self.register()
        self.assertEqual(Role.STUDENT, user.get_role())
        self.assertIs(user, self.store.identity.authenticate("20261234", "s3cret-pass"))
        self.assertEqual(("20261234", "Welcome to campus parking, Nour Adel."), self.notifier.log[-1])

    def test_staff_and_visitors_can_register_too(self):
        self.assertEqual(Role.STAFF, self.register(role="STAFF", user_id="T777", email="t@cu.edu.eg", group="Engineering").get_role())
        self.assertEqual(Role.VISITOR, self.register(role="VISITOR", user_id="guest.1", email="g@x.com", group="").get_role())

    def test_privileged_roles_cannot_be_self_registered(self):
        for role in ("ADMIN", "POLICE", "PEO", "FINANCE"):
            with self.subTest(role=role):
                with self.assertRaises(RoleNotAllowed):
                    self.register(role=role, user_id="X" + role)

    def test_unknown_role_is_a_value_error(self):
        with self.assertRaises(ValueError):
            self.register(role="KING")

    def test_duplicate_id_is_refused_ignoring_case(self):
        with self.assertRaises(AccountAlreadyExists):
            self.register(user_id="s001")                          # S001 exists

    def test_duplicate_email_is_refused_ignoring_case(self):
        with self.assertRaises(AccountAlreadyExists):
            self.register(email="Mona@CU.edu.eg")             # T001 already uses mona@cu.edu.eg

    def test_input_validation(self):
        bad = {
            "short password": dict(password="abc1234"),
            "password equals id": dict(user_id="abcdefgh1", password="abcdefgh1"),
            "id with spaces": dict(user_id="my id"),
            "id too short": dict(user_id="ab"),
            "blank name": dict(name="   "),
            "bad email": dict(email="not-an-email"),
            "student without faculty": dict(group=""),
        }
        for label, over in bad.items():
            with self.subTest(label):
                with self.assertRaises(ValueError):
                    self.register(**over)
        self.assertNotIn("20261234", [u.user_id for u in self.store.identity.all_users()])   # nothing half-created

    def test_boundary_password_of_exactly_eight_characters_is_accepted(self):
        self.assertIsNotNone(self.register(password="12345678"))

    def test_names_and_ids_are_trimmed(self):
        user = self.register(user_id="  20269999 ", name="  Nour  ", email=" n2@cu.edu.eg ")
        self.assertEqual(("20269999", "Nour", "n2@cu.edu.eg"), (user.user_id, user.name, user.email))


if __name__ == "__main__":
    unittest.main()
