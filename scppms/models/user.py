"""
User hierarchy.

User is an ABSTRACT base class (ABSTRACTION): it defines the shape every
kind of user must have but can never be instantiated directly.
Student / Staff / Visitor / Admin / Officer each INHERIT from it and
override get_role() and get_daily_pass_limit() -- calling either method
on a plain `User` reference and getting different behaviour per actual
subclass is POLYMORPHISM.
Each attribute is private (ENCAPSULATION) and reached only through a
property / method, so callers never poke at internal state directly.
"""
from __future__ import annotations

from abc import ABC, abstractmethod

from ..enums import OfficerType, Role


class User(ABC):
    """Abstract base for every person who uses SCPPMS."""

    def __init__(self, user_id: str, name: str, email: str, phone: str = ""):
        self._user_id = user_id
        self._name = name
        self._email = email
        self._phone = phone
        self._notifications: list[str] = []

    # ---- encapsulated read access ----
    @property
    def user_id(self) -> str:
        return self._user_id

    @property
    def name(self) -> str:
        return self._name

    @property
    def email(self) -> str:
        return self._email

    @property
    def notifications(self) -> list[str]:
        return list(self._notifications)

    # ---- abstract: must be overridden (ABSTRACTION / POLYMORPHISM) ----
    @abstractmethod
    def get_role(self) -> Role:
        raise NotImplementedError

    def get_daily_pass_limit(self) -> int:
        """BR-06 default: 0 visitor passes/day unless overridden."""
        return 0

    def notify(self, msg: str) -> None:
        """FR-wide: every controller calls this instead of talking to a
        concrete notifier directly, so the user model stays UI-agnostic."""
        self._notifications.append(msg)

    def __repr__(self) -> str:  # pragma: no cover - cosmetic
        return f"{type(self).__name__}({self._user_id!r}, {self._name!r})"


class Student(User):
    def __init__(self, user_id: str, name: str, email: str, faculty: str, phone: str = ""):
        super().__init__(user_id, name, email, phone)
        self.faculty = faculty

    def get_role(self) -> Role:
        return Role.STUDENT

    def get_daily_pass_limit(self) -> int:
        return 2  # BR-06


class Staff(User):
    def __init__(self, user_id: str, name: str, email: str, department: str, phone: str = ""):
        super().__init__(user_id, name, email, phone)
        self.department = department

    def get_role(self) -> Role:
        return Role.STAFF

    def get_daily_pass_limit(self) -> int:
        return 5  # BR-06


class Visitor(User):
    def __init__(self, user_id: str, name: str, email: str, phone: str = ""):
        super().__init__(user_id, name, email, phone)
        self._phone_verified = False

    def get_role(self) -> Role:
        return Role.VISITOR

    def verify_phone(self, code: str, expected_code: str) -> bool:
        self._phone_verified = code == expected_code
        return self._phone_verified

    @property
    def phone_verified(self) -> bool:
        return self._phone_verified


class Admin(User):
    def __init__(self, user_id: str, name: str, email: str, department: str = "Parking Operations", phone: str = ""):
        super().__init__(user_id, name, email, phone)
        self.department = department

    def get_role(self) -> Role:
        return Role.ADMIN


class FinanceOfficer(User):
    def __init__(self, user_id: str, name: str, email: str, phone: str = ""):
        super().__init__(user_id, name, email, phone)

    def get_role(self) -> Role:
        return Role.FINANCE


class Officer(User):
    """Covers both PEOs and Campus Police (officer_type)."""

    def __init__(self, user_id: str, name: str, email: str, badge_no: str,
                 officer_type: OfficerType = OfficerType.PEO, phone: str = ""):
        super().__init__(user_id, name, email, phone)
        self.badge_no = badge_no
        self.officer_type = officer_type

    def get_role(self) -> Role:
        return Role.POLICE if self.officer_type == OfficerType.POLICE else Role.PEO
