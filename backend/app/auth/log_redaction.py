"""Mask access tokens in server log lines (ARC-005, ADR-002 section 5).

``WS /ws/alarms?token=<jwt>`` carries the access token in the query string,
because the browser WebSocket API cannot send an ``Authorization`` header.
uvicorn writes the full path **with the query string** into its log for every
WebSocket handshake (``'%s - "WebSocket %s" [accepted]'``, ``... 403`` and other
close codes, logger ``uvicorn.error``) and for every HTTP request (logger
``uvicorn.access``). Anybody who can read that log could reuse the token for
up to 8 h (RISK-006, RISK-007, KVKK).

:class:`TokenRedactingFilter` replaces the value of every ``token=`` /
``access_token=`` query parameter with ``*``. uvicorn passes the URL as a log
*argument*, so the filter masks the string arguments **in place and keeps their
number and order**: uvicorn's ``AccessFormatter`` unpacks exactly five
``record.args`` (client, method, path, HTTP version, status). Replacing the
record by its rendered text with empty ``args`` - the first idea - made every
HTTP access line fail with ``ValueError`` in the formatter (found with a real
uvicorn process on 28.11). Only if a token is still visible after that (a
token hidden in a non-string argument) the rendered text is used as a last
resort: a less readable line is better than a leaked token.

Our own code never logs tokens (audit entries use the path without query).
"""
from __future__ import annotations

import logging
import re
from collections.abc import Mapping

# Both uvicorn loggers: WebSocket lines go to uvicorn.error, HTTP lines to uvicorn.access.
UVICORN_LOGGERS: tuple[str, ...] = ("uvicorn.error", "uvicorn.access")
MASK = "*"
_TOKEN_PARAMETER = re.compile(r"([?&](?:access_)?token=)[^&\s\"']+", re.IGNORECASE)


def redact_tokens(text: str) -> str:
    """``/ws/alarms?token=abc&x=1`` -> ``/ws/alarms?token=*&x=1``."""
    return _TOKEN_PARAMETER.sub(lambda match: match.group(1) + MASK, text)


# Controls RISK-006, RISK-007
class TokenRedactingFilter(logging.Filter):
    """Logging filter that masks token query parameters; never drops a record."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = redact_tokens(record.msg)
        if isinstance(record.args, tuple):
            record.args = tuple(_mask(value) for value in record.args)
        elif isinstance(record.args, Mapping):
            record.args = {key: _mask(value) for key, value in record.args.items()}
        try:
            rendered = record.getMessage()
        except Exception:  # noqa: BLE001 - a broken record is logged unchanged
            return True
        masked = redact_tokens(rendered)
        if masked != rendered:  # last resort, see module docstring
            record.msg, record.args = masked, ()
        return True


def _mask(value: object) -> object:
    return redact_tokens(value) if isinstance(value, str) else value


def install_token_redaction(logger_names: tuple[str, ...] = UVICORN_LOGGERS) -> None:
    """Attach the filter to the uvicorn loggers once (idempotent).

    uvicorn configures logging before it imports the application, so a filter
    added here (from ``create_app``) stays in place for the whole run.
    """
    for name in logger_names:
        logger = logging.getLogger(name)
        if not any(isinstance(f, TokenRedactingFilter) for f in logger.filters):
            logger.addFilter(TokenRedactingFilter())
