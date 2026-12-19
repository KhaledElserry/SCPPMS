"""
AccountController - self-service sign-up (the prototype's stand-in for FR1's SSO).

Anyone can create a Student, Staff or Visitor account. Admin, parking officers,
campus police and finance staff are provisioned by the university, so they can
never be created from a public form (role check below, not just a hidden option).
"""
from __future__ import annotations

import re

from ..enums import Role
from ..exceptions import AccountAlreadyExists, RoleNotAllowed
from ..external import Notifier
from ..models import Staff, Student, User, Visitor
from ..store import Store

SELF_SERVICE_ROLES = {Role.STUDENT, Role.STAFF, Role.VISITOR}
MIN_PASSWORD_LENGTH = 8
_ID = re.compile(r"^[A-Za-z0-9._-]{3,30}$")
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class AccountController:
    def __init__(self, store: Store, notifier: Notifier):
        self.store = store
        self.notifier = notifier

    def register_account(self, role: str, user_id: str, name: str, email: str,
                         password: str, group: str = "") -> User:
        """`group` is the faculty (students) or department (staff); visitors have none."""
        try:
            role_enum = Role(str(role).upper())
        except ValueError:
            raise ValueError(f"Unknown role: {role}") from None
        if role_enum not in SELF_SERVICE_ROLES:
            raise RoleNotAllowed("This kind of account is created by the university, not on the sign-up form")

        user_id, name, email, group = (user_id or "").strip(), (name or "").strip(), (email or "").strip(), (group or "").strip()
        if not _ID.match(user_id):
            raise ValueError("ID must be 3 to 30 letters, digits, dots, dashes or underscores")
        if not 2 <= len(name) <= 80:
            raise ValueError("Enter your full name")
        if not _EMAIL.match(email):
            raise ValueError("Enter a valid email address")
        if len(password or "") < MIN_PASSWORD_LENGTH:
            raise ValueError(f"Password must be at least {MIN_PASSWORD_LENGTH} characters")
        if password == user_id:
            raise ValueError("Password must not be the same as your ID")
        if role_enum != Role.VISITOR and not group:
            raise ValueError("Enter your faculty" if role_enum == Role.STUDENT else "Enter your department")

        if self.store.identity.id_taken(user_id):
            raise AccountAlreadyExists("That ID is already registered")
        if self.store.identity.email_taken(email):
            raise AccountAlreadyExists("That email is already registered")

        if role_enum == Role.STUDENT:
            user: User = Student(user_id, name, email, group)
        elif role_enum == Role.STAFF:
            user = Staff(user_id, name, email, group)
        else:
            user = Visitor(user_id, name, email)
        self.store.add_user(user, password)
        self.notifier.send(user_id, f"Welcome to campus parking, {name}.")
        return user
