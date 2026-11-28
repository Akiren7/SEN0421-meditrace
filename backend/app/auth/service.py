"""Login with lockout and demo-user seeding (ARC-005, REQ-008).

Lockout rule (SRS REQ-008, ADR-002): the 5th consecutive failed login locks the
account for 15 min. While it is locked every attempt is answered with HTTP 423,
even with the right password, and the lock is not extended. A successful login
resets the counter. The clock is injectable (``AuthService.clock``) so that
tests can move time instead of sleeping.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum

from app.auth.identity import ROLES, Role
from app.auth.passwords import Passwords
from app.models import utc_now
from app.storage.repository import Repository, UserRecord

MAX_FAILED_ATTEMPTS = 5
LOCK_DURATION = timedelta(minutes=15)

# One demo account per role (A6.4); created only with DEMO_USERS=1 / development mode.
DEMO_USERNAMES: dict[Role, str] = {role: role.lower() for role in ROLES}


class LoginStatus(StrEnum):
    """Outcome of :meth:`AuthService.authenticate`."""

    OK = "OK"
    INVALID = "INVALID"  # unknown user or wrong password -> 401 (same answer for both)
    LOCKED = "LOCKED"  # account locked (now or by this attempt) -> 423


@dataclass(frozen=True)
class LoginResult:
    """What happened at one login attempt (the router maps it to HTTP, audit and hazard log)."""

    status: LoginStatus
    user: UserRecord | None = None
    failed_attempts: int = 0  # consecutive failures including this one
    just_locked: bool = False  # this attempt was the 5th failure


# Implements REQ-008
# Controls RISK-006
class AuthService:
    """Checks credentials and maintains the failed-login counter of each account."""

    def __init__(self, passwords: Passwords, clock: Callable[[], datetime] = utc_now) -> None:
        self.passwords = passwords
        self.clock = clock

    def authenticate(self, repo: Repository, username: str, password: str) -> LoginResult:
        """Check one login attempt and commit the new counter / lock state."""
        now = self.clock()
        user = repo.get_user(username, for_update=True)
        if user is None:
            self.passwords.verify_dummy(password)  # similar timing for unknown users
            return LoginResult(LoginStatus.INVALID)

        if user.locked_until is not None and now < user.locked_until:
            return LoginResult(LoginStatus.LOCKED, user, failed_attempts=user.failed_attempts)

        if self.passwords.verify(user.password_hash, password):
            if user.failed_attempts or user.locked_until is not None:
                repo.set_login_state(username, failed_attempts=0, locked_until=None)
            if self.passwords.needs_rehash(user.password_hash):
                repo.set_password_hash(username, self.passwords.hash(password))
            repo.commit()
            return LoginResult(LoginStatus.OK, user)

        failures = user.failed_attempts + 1
        if failures >= MAX_FAILED_ATTEMPTS:
            # The counter restarts with the lock: 5 new attempts once the 15 min are over.
            repo.set_login_state(username, failed_attempts=0, locked_until=now + LOCK_DURATION)
            repo.commit()
            return LoginResult(LoginStatus.LOCKED, user, failed_attempts=failures, just_locked=True)
        repo.set_login_state(username, failed_attempts=failures, locked_until=None)
        repo.commit()
        return LoginResult(LoginStatus.INVALID, user, failed_attempts=failures)

    def ensure_demo_users(self, repo: Repository, password: str) -> list[str]:
        """Create the missing demo users (idempotent); return the usernames created.

        Existing accounts are left unchanged (their password is not reset).
        """
        created = []
        for role, username in DEMO_USERNAMES.items():
            if repo.get_user(username) is None:
                repo.add_user(username, role, self.passwords.hash(password))
                created.append(username)
        repo.commit()
        return created
