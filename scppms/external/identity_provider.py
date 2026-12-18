"""
Simulates the university SSO / IdP (FR1). The real SAML/SSO flow is out
of scope for the prototype; FakeIdentityProvider just checks a password
against a small in-memory directory so the CLI can demonstrate RBAC
(each role only sees its own menu).
"""
from __future__ import annotations

from abc import ABC, abstractmethod

from ..models.user import User


class IdentityProvider(ABC):
    @abstractmethod
    def authenticate(self, user_id: str, password: str) -> User | None:
        raise NotImplementedError


class FakeIdentityProvider(IdentityProvider):
    def __init__(self):
        self._directory: dict[str, tuple[str, User]] = {}  # user_id -> (password, User)

    def register(self, user: User, password: str) -> None:
        self._directory[user.user_id] = (password, user)

    def authenticate(self, user_id: str, password: str) -> User | None:
        entry = self._directory.get(user_id)
        if entry is None:
            return None
        stored_password, user = entry
        if stored_password != password:
            return None
        return user

    def get(self, user_id: str) -> User | None:
        entry = self._directory.get(user_id)
        return entry[1] if entry else None

    def all_users(self) -> list[User]:
        return [u for _, u in self._directory.values()]
