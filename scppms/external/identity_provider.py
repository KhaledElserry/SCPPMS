"""
Simulates the university SSO / IdP (FR1). The real SAML/SSO flow is out
of scope for the prototype; FakeIdentityProvider checks a password against
a small in-memory directory so the apps can demonstrate RBAC (each role only
sees its own menu).

Passwords are never kept in clear: each one is stored as a salted PBKDF2-SHA256
hash (standard library only). Now that anyone can create an account from the
web form, a leaked database file must not leak passwords.
"""
from __future__ import annotations

import hashlib
import hmac
import secrets
from abc import ABC, abstractmethod

from ..models.user import User

_PREFIX = "pbkdf2_sha256"


class IdentityProvider(ABC):
    @abstractmethod
    def authenticate(self, user_id: str, password: str) -> User | None:
        raise NotImplementedError


class FakeIdentityProvider(IdentityProvider):
    ITERATIONS = 120_000          # tests lower this: hashing speed is not what they check

    def __init__(self):
        self._directory: dict[str, tuple[str, User]] = {}  # user_id -> (stored hash, User)

    # ---- hashing
    @classmethod
    def _hash(cls, password: str) -> str:
        salt = secrets.token_hex(16)
        digest = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), cls.ITERATIONS).hex()
        return f"{_PREFIX}${cls.ITERATIONS}${salt}${digest}"

    @staticmethod
    def _matches(stored: str, password: str) -> bool:
        try:
            _, iterations, salt, digest = stored.split("$")
            candidate = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), int(iterations)).hex()
        except ValueError:
            return False
        return hmac.compare_digest(candidate, digest)

    # ---- directory
    def register(self, user: User, password: str) -> None:
        self._directory[user.user_id] = (self._hash(password), user)

    def restore(self, user: User, stored: str) -> None:
        """Used when loading a database: keep a stored hash as it is. A value that is
        not a hash comes from a database written before hashing existed; hash it now."""
        if not stored.startswith(_PREFIX + "$"):
            stored = self._hash(stored)
        self._directory[user.user_id] = (stored, user)

    def authenticate(self, user_id: str, password: str) -> User | None:
        entry = self._directory.get(user_id)
        if entry is None:
            # spend the same time as a real check, so response time does not reveal which IDs exist
            self._matches(self._DUMMY, password)
            return None
        stored, user = entry
        return user if self._matches(stored, password) else None

    _DUMMY = f"{_PREFIX}$1$00$00"

    def get(self, user_id: str) -> User | None:
        entry = self._directory.get(user_id)
        return entry[1] if entry else None

    def id_taken(self, user_id: str) -> bool:
        wanted = user_id.casefold()
        return any(uid.casefold() == wanted for uid in self._directory)

    def email_taken(self, email: str) -> bool:
        wanted = email.casefold()
        return any(u.email.casefold() == wanted for _, u in self._directory.values())

    def all_users(self) -> list[User]:
        return [u for _, u in self._directory.values()]
