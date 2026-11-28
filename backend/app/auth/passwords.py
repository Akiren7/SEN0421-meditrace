"""Argon2id password hashing (``argon2-cffi``, REQ-008 acceptance criterion 1).

Production uses the library defaults (Argon2id, t=3, m=64 MiB, p=4). Tests pass
a fast hasher to ``create_app`` (``tests/conftest.py``); a hash made with other
parameters is upgraded at the next successful login (``check_needs_rehash``).
"""
from __future__ import annotations

import secrets

from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError


def default_password_hasher() -> PasswordHasher:
    """Argon2id with the argon2-cffi default (RFC 9106 low-memory) parameters."""
    return PasswordHasher(type=Type.ID)


# Implements REQ-008
# Controls RISK-006
class Passwords:
    """Hashes and verifies passwords; passwords and hashes are never logged."""

    def __init__(self, hasher: PasswordHasher) -> None:
        if hasher.type is not Type.ID:
            raise ValueError("MediTrace stores Argon2id hashes only")
        self._hasher = hasher
        # Verified instead of a real hash for unknown users: same work, no user enumeration.
        self._dummy_hash = hasher.hash(secrets.token_urlsafe(24))

    def hash(self, password: str) -> str:
        """Return an Argon2id hash (``$argon2id$...``)."""
        return self._hasher.hash(password)

    def verify(self, password_hash: str, password: str) -> bool:
        """True only if ``password`` matches; a corrupt hash counts as a mismatch."""
        try:
            return self._hasher.verify(password_hash, password)
        except (VerifyMismatchError, VerificationError, InvalidHashError):
            return False

    def verify_dummy(self, password: str) -> None:
        """Spend the same time as a real check (unknown username)."""
        self.verify(self._dummy_hash, password)

    def needs_rehash(self, password_hash: str) -> bool:
        """True if the hash was made with other parameters than the current ones."""
        try:
            return self._hasher.check_needs_rehash(password_hash)
        except InvalidHashError:
            return True
