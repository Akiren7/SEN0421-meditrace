"""Runtime settings of the MediTrace backend, read from environment variables.

Variables
---------
``DATABASE_URL``
    SQLAlchemy URL. Default ``sqlite:///./meditrace.db`` when the keys are set
    (in-memory ``sqlite://`` when they are not, see below). Docker Compose uses
    ``postgresql+psycopg://...`` (PostgreSQL 16).
``DATA_KEY``
    Base64 of 32 random bytes: AES-256-GCM key of the Encrypted Data Layer
    (ARC-007, REQ-010).
``INDEX_KEY``
    Base64 of 32 random bytes: HMAC-SHA256 key of the patient-name blind index
    (PLN-05, ADR-001). Must differ from ``DATA_KEY`` (key separation).
``JWT_SECRET``
    Secret of at least 32 bytes that signs the HS256 access tokens of ARC-005
    (REQ-008, REQ-009, ADR-002).
``DEMO_USERS``
    ``1`` creates the demo users ``admin``, ``doctor``, ``nurse`` and
    ``auditor`` (one per role) at start-up. Always on in the in-memory
    development mode.
``DEMO_PASSWORD``
    Password of the demo users. Required with ``DEMO_USERS=1``; without it the
    in-memory development mode starts without demo users (a password is never
    hard-coded).

Keys are never committed to the repository (REQ-010, acceptance criterion 5);
see ``.env.example`` for how to generate them.

Development mode: when *both* keys and ``DATABASE_URL`` are missing, the
backend starts with random per-run keys **and an in-memory database** and logs
a warning, so ``uvicorn app.main:app --reload`` works without set-up. Random
keys are never combined with a persistent database: after a restart (every
code change with ``--reload``) the old rows could not be decrypted any more
and re-pairing would fail. Missing keys with a persistent ``DATABASE_URL`` are
therefore a configuration error. ``JWT_SECRET`` follows the same rule: a
missing secret gives a random per-run secret (with a warning) only for an
in-memory database, otherwise start-up fails.
"""
from __future__ import annotations

import base64
import binascii
import logging
import os
import secrets
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import timedelta

logger = logging.getLogger("meditrace.config")

DEFAULT_DATABASE_URL = "sqlite:///./meditrace.db"
IN_MEMORY_DATABASE_URL = "sqlite://"
KEY_BYTES = 32  # AES-256 key length; also used for the HMAC key
MIN_JWT_SECRET_BYTES = 32  # RFC 7518 3.2: an HS256 key at least as long as the hash output
TOKEN_LIFETIME = timedelta(hours=8)  # one ward shift (ADR-002)


def is_in_memory_sqlite(database_url: str) -> bool:
    """True for ``sqlite://`` / ``sqlite:///:memory:`` (data lives only in this process)."""
    url = database_url.strip()
    return url in ("sqlite://", "sqlite:///:memory:") or (
        url.startswith("sqlite") and "mode=memory" in url
    )


class ConfigError(ValueError):
    """Raised when a setting is present but unusable (e.g. wrong key length)."""


def generate_key() -> str:
    """Return a new random key in the format expected by ``DATA_KEY`` / ``INDEX_KEY``."""
    return base64.b64encode(secrets.token_bytes(KEY_BYTES)).decode("ascii")


def decode_key(name: str, value: str) -> bytes:
    """Decode a base64 key and check that it is exactly 32 bytes long."""
    try:
        key = base64.b64decode(value.strip(), validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ConfigError(f"{name} is not valid base64") from exc
    if len(key) != KEY_BYTES:
        raise ConfigError(f"{name} must decode to {KEY_BYTES} bytes, got {len(key)}")
    return key


def decode_jwt_secret(value: str) -> bytes:
    """Return ``JWT_SECRET`` as bytes; it must be at least 32 bytes long."""
    secret = value.strip().encode("utf-8")
    if len(secret) < MIN_JWT_SECRET_BYTES:
        raise ConfigError(
            f"JWT_SECRET must be at least {MIN_JWT_SECRET_BYTES} bytes, got {len(secret)}"
        )
    return secret


def _random_jwt_secret() -> bytes:
    return secrets.token_bytes(MIN_JWT_SECRET_BYTES)


@dataclass(frozen=True)
class Settings:
    """Immutable settings object passed to :func:`app.main.create_app`."""

    database_url: str
    data_key: bytes
    index_key: bytes
    ephemeral_keys: bool = False
    # Programmatic construction (tests) gets a random secret; from_env() enforces the rules.
    jwt_secret: bytes = field(default_factory=_random_jwt_secret)
    token_lifetime: timedelta = TOKEN_LIFETIME
    demo_users: bool = False
    demo_password: str | None = None

    def __post_init__(self) -> None:
        for name, key in (("DATA_KEY", self.data_key), ("INDEX_KEY", self.index_key)):
            if len(key) != KEY_BYTES:
                raise ConfigError(f"{name} must be {KEY_BYTES} bytes, got {len(key)}")
        if self.data_key == self.index_key:
            raise ConfigError("DATA_KEY and INDEX_KEY must be different keys")
        if len(self.jwt_secret) < MIN_JWT_SECRET_BYTES:
            raise ConfigError(f"JWT_SECRET must be at least {MIN_JWT_SECRET_BYTES} bytes")
        if self.jwt_secret in (self.data_key, self.index_key):
            raise ConfigError("JWT_SECRET must differ from DATA_KEY and INDEX_KEY")
        if self.token_lifetime <= timedelta(0):
            raise ConfigError("the token lifetime must be positive")
        if self.demo_users and not self.demo_password:
            raise ConfigError("demo users need DEMO_PASSWORD")

    def __repr__(self) -> str:  # never print key material or passwords
        return (
            f"Settings(database_url={self.database_url!r}, data_key=<hidden>, "
            f"index_key=<hidden>, ephemeral_keys={self.ephemeral_keys}, jwt_secret=<hidden>, "
            f"token_lifetime={self.token_lifetime}, demo_users={self.demo_users})"
        )

    # Controls RISK-007
    @classmethod
    def from_env(cls, environ: Mapping[str, str] | None = None) -> Settings:
        """Build settings from ``environ`` (default: ``os.environ``)."""
        env = os.environ if environ is None else environ
        configured_url = env.get("DATABASE_URL", "").strip()
        raw_data_key = env.get("DATA_KEY", "").strip()
        raw_index_key = env.get("INDEX_KEY", "").strip()

        if not raw_data_key and not raw_index_key:
            database_url = configured_url or IN_MEMORY_DATABASE_URL
            if not is_in_memory_sqlite(database_url):
                raise ConfigError(
                    "DATA_KEY and INDEX_KEY are required for a persistent DATABASE_URL "
                    "(random per-run keys would make stored data unreadable after a restart)"
                )
            logger.warning(
                "DATA_KEY and INDEX_KEY are not set: development mode with random keys and "
                "an in-memory database - all data is lost when the server stops or reloads. "
                "Set both keys (see .env.example) for persistent storage."
            )
            return cls(
                database_url=database_url,
                data_key=secrets.token_bytes(KEY_BYTES),
                index_key=secrets.token_bytes(KEY_BYTES),
                ephemeral_keys=True,
                **_auth_settings(env, database_url, development=True),
            )
        if not raw_data_key or not raw_index_key:
            missing = "DATA_KEY" if not raw_data_key else "INDEX_KEY"
            raise ConfigError(f"{missing} is not set (set both DATA_KEY and INDEX_KEY)")

        database_url = configured_url or DEFAULT_DATABASE_URL
        return cls(
            database_url=database_url,
            data_key=decode_key("DATA_KEY", raw_data_key),
            index_key=decode_key("INDEX_KEY", raw_index_key),
            **_auth_settings(env, database_url, development=False),
        )


# Implements REQ-008
# Controls RISK-006
def _auth_settings(env: Mapping[str, str], database_url: str, *, development: bool) -> dict:
    """``JWT_SECRET``, ``DEMO_USERS`` and ``DEMO_PASSWORD`` (ARC-005, ADR-002)."""
    raw_secret = env.get("JWT_SECRET", "").strip()
    if raw_secret:
        jwt_secret = decode_jwt_secret(raw_secret)
    elif is_in_memory_sqlite(database_url):
        logger.warning(
            "JWT_SECRET is not set: random per-run token secret (in-memory database only); "
            "all tokens become invalid when the server stops or reloads."
        )
        jwt_secret = _random_jwt_secret()
    else:
        raise ConfigError("JWT_SECRET is required for a persistent DATABASE_URL (see .env.example)")

    demo_users = env.get("DEMO_USERS", "").strip() == "1" or development
    demo_password = env.get("DEMO_PASSWORD", "").strip() or None
    if demo_users and demo_password is None:
        if not development:
            raise ConfigError("DEMO_USERS=1 needs DEMO_PASSWORD (see .env.example)")
        logger.warning("DEMO_PASSWORD is not set: development mode starts without demo users.")
        demo_users = False
    return {"jwt_secret": jwt_secret, "demo_users": demo_users, "demo_password": demo_password}
