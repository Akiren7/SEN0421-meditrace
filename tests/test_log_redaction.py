"""Access tokens never appear in uvicorn log lines (ARC-005, ADR-002 section 5).

``TestClient`` does not run uvicorn, so its log lines are rebuilt here with
uvicorn's own format strings and loggers (``uvicorn/protocols/websockets/*`` and
``uvicorn/protocols/http/*``, version 0.54.0). The end-to-end check with a real
uvicorn process is recorded in the Report 3 notes.
"""
from __future__ import annotations

import logging

import pytest
from uvicorn.logging import AccessFormatter, DefaultFormatter

from app.auth.log_redaction import (
    UVICORN_LOGGERS,
    TokenRedactingFilter,
    install_token_redaction,
    redact_tokens,
)
from app.main import create_app

JWT = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJudXJzZSJ9.c2lnbmF0dXJl"
CLIENT = ("127.0.0.1", 51234)


def uvicorn_record(logger: str, fmt: str, *args) -> logging.LogRecord:
    return logging.LogRecord(logger, logging.INFO, "uvicorn", 0, fmt, args, None)


@pytest.mark.parametrize(
    ("logger", "fmt", "args"),
    [
        ("uvicorn.error", '%s - "WebSocket %s" [accepted]', (CLIENT, f"/ws/alarms?token={JWT}")),
        ("uvicorn.error", '%s - "WebSocket %s" 403', (CLIENT, f"/ws/alarms?token={JWT}")),
        ("uvicorn.error", '%s - "WebSocket %s" %d', (CLIENT, f"/ws/alarms?token={JWT}", 4403)),
        ("uvicorn.access", '%s - "%s %s HTTP/%s" %d', ("127.0.0.1:51234", "GET", f"/alarms?token={JWT}", "1.1", 200)),
    ],
)
def test_token_in_uvicorn_log_lines_is_masked(logger, fmt, args):
    """TC-009 / REQ-009: the JWT of WS /ws/alarms?token= never reaches the log (RISK-006, RISK-007)."""
    record = uvicorn_record(logger, fmt, *args)
    assert TokenRedactingFilter().filter(record) is True  # the line itself is kept
    line = record.getMessage()
    assert JWT not in line and "eyJ" not in line
    assert "token=*" in line
    assert line.startswith(fmt.split("%s", 1)[0] + str(args[0]))  # rest of the line unchanged


def test_other_query_parameters_are_kept():
    """TC-009 / REQ-009: only token values are masked; other parameters and paths stay readable."""
    assert redact_tokens(f"/ws/alarms?token={JWT}&patient_id=P1") == "/ws/alarms?token=*&patient_id=P1"
    assert redact_tokens(f"/x?limit=5&access_token={JWT}") == "/x?limit=5&access_token=*"
    assert redact_tokens("/audit?actor=nurse&action=auth.login") == "/audit?actor=nurse&action=auth.login"
    assert redact_tokens("/patients/token=P1/readings") == "/patients/token=P1/readings"  # path, not query
    record = uvicorn_record("uvicorn.error", "Started server process [%d]", 4242)
    TokenRedactingFilter().filter(record)
    assert (record.msg, record.args) == ("Started server process [%d]", (4242,))  # untouched


def test_create_app_installs_the_filter_on_both_uvicorn_loggers_once():
    """TC-009 / REQ-009: uvicorn.error (WebSocket lines) and uvicorn.access (HTTP lines), no duplicates."""
    for name in UVICORN_LOGGERS:
        logger = logging.getLogger(name)
        logger.filters = [f for f in logger.filters if not isinstance(f, TokenRedactingFilter)]
    from conftest import make_test_settings

    create_app(make_test_settings()).state.database.dispose()
    install_token_redaction()
    for name in UVICORN_LOGGERS:
        filters = [f for f in logging.getLogger(name).filters if isinstance(f, TokenRedactingFilter)]
        assert len(filters) == 1, name


def test_filter_masks_records_logged_through_the_uvicorn_logger(caplog):
    """TC-009 / REQ-009: a line logged on uvicorn.error the way uvicorn does it arrives masked."""
    install_token_redaction()
    logger = logging.getLogger("uvicorn.error")
    with caplog.at_level(logging.INFO, logger="uvicorn.error"):
        logger.info('%s - "WebSocket %s" [accepted]', CLIENT, f"/ws/alarms?token={JWT}")
    assert JWT not in caplog.text and "/ws/alarms?token=*" in caplog.text


@pytest.mark.parametrize(
    ("formatter", "fmt", "args", "expected"),
    [
        (
            AccessFormatter('%(levelprefix)s %(client_addr)s - "%(request_line)s" %(status_code)s', use_colors=False),
            '%s - "%s %s HTTP/%s" %d',
            ("127.0.0.1:51234", "GET", f"/alarms?token={JWT}", "1.1", 200),
            'INFO:     127.0.0.1:51234 - "GET /alarms?token=* HTTP/1.1" 200 OK',
        ),
        (
            DefaultFormatter("%(levelprefix)s %(message)s", use_colors=False),
            '%s - "WebSocket %s" [accepted]',
            ("127.0.0.1:51234", f"/ws/alarms?token={JWT}"),
            'INFO:     127.0.0.1:51234 - "WebSocket /ws/alarms?token=*" [accepted]',
        ),
    ],
)
def test_masked_lines_still_work_with_uvicorn_formatters(formatter, fmt, args, expected):
    """TC-009 / REQ-009: uvicorn's AccessFormatter unpacks 5 args - masking must keep them."""
    record = uvicorn_record("uvicorn.access", fmt, *args)
    TokenRedactingFilter().filter(record)
    assert len(record.args) == len(args)
    assert formatter.format(record) == expected


def test_token_hidden_in_a_non_string_argument_is_still_masked():
    """TC-009 / REQ-009: last resort - a token inside e.g. bytes is masked in the rendered text."""
    record = uvicorn_record("uvicorn.error", "query %s", f"/ws/alarms?token={JWT}".encode())
    TokenRedactingFilter().filter(record)
    assert JWT not in record.getMessage()


def test_broken_record_is_passed_through():
    """TC-009 / REQ-009: a record whose arguments do not fit its format is not dropped."""
    record = uvicorn_record("uvicorn.error", "%s %s", "only-one")
    assert TokenRedactingFilter().filter(record) is True


def test_mapping_arguments_and_non_string_messages_are_handled():
    """TC-009 / REQ-009: %(name)s-style arguments are masked; a non-string message is left alone."""
    record = logging.LogRecord("uvicorn.error", logging.INFO, "x", 0, "open %(url)s", None, None)
    record.args = {"url": f"/ws/alarms?token={JWT}", "n": 1}
    TokenRedactingFilter().filter(record)
    assert record.getMessage() == "open /ws/alarms?token=*" and record.args["n"] == 1
    record = uvicorn_record("uvicorn.error", 12345)
    assert TokenRedactingFilter().filter(record) is True and record.getMessage() == "12345"
    record = logging.LogRecord("uvicorn.error", logging.INFO, "x", 0, f"/ws/alarms?token={JWT}", None, None)
    TokenRedactingFilter().filter(record)  # no arguments at all
    assert record.getMessage() == "/ws/alarms?token=*"
