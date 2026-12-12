"""Compliance Reporter v1 (ARC-009) — generates the REQ traceability matrix and the compliance PDF.

Usage (from the repository root)::

    pytest --junitxml=report.xml
    (cd frontend && npx vitest --run --reporter=junit --outputFile.junit=vitest-report.xml)
    python -m tools.trace.trace [--out docs/traceability.md] [--junit report.xml]
                                [--vitest-junit frontend/vitest-report.xml]
                                [--records docs/test/results] [--pdf compliance-report.pdf]
                                [--fail-on-failing]

The Markdown matrix needs the standard library only. ``--pdf`` (Sprint 4, PLN-21) uses
ReportLab, a tool-only SOUP item pinned in ``tools/requirements.txt``; it is imported only
when ``--pdf`` is given. The tool runs in CI, never at runtime (design decision 5).

Exit codes
----------
- ``0``  report written (always, unless ``--fail-on-failing`` is given);
- ``1``  ``--fail-on-failing`` and at least one **Must** requirement is FAILING;
- ``2``  ``--fail-on-failing`` and the report could not be built or trusted: missing SRS, a
         given result file or record folder is missing, a test record is malformed, or the
         PDF could not be written. Without results a failure would be hidden (RCM-010).

Expected input formats
----------------------
1. ``docs/SRS.md`` — one block per requirement::

       ### REQ-002 — Plausibility check
       | Attribute | Value |
       | --- | --- |
       | Priority | Must |                      <- Must / Should / Optional / Reserved
       | Related risks | RISK-002, RISK-005 |     <- every RISK-xxx in this cell, or "–"

   A block starts at a level-3 heading ``### REQ-xxx`` and ends at the next heading of
   level 1–3. Other mentions of REQ IDs in the SRS are ignored. ``Priority | Reserved``
   marks an unused ID (e.g. REQ-021); it is listed but not evaluated.
2. pytest tests — ``tests/**/*.py``, read with ``ast``: module-level ``test*`` functions
   and ``test*`` methods of ``Test*`` classes. The first docstring line must start with
   ``TC-xxx / REQ-xxx[, REQ-yyy][ (partial)]:``. Tests without this tag are ignored.
3. Vitest tests — ``frontend/src/**/*.test.ts(x)``: ``it("TC-xxx / REQ-xxx[ (partial)]: ...")``
   or ``test(...)``. Results come from the Vitest JUnit file (``--vitest-junit``), matched by
   file (``classname``) and test title (``name`` = ``describe > … > title``).
4. Implementation tags — a comment line ``# Implements REQ-xxx[, REQ-yyy]`` in
   ``backend/**/*.py``, ``simulator/**/*.py`` and ``tools/**/*.py`` (and
   ``// Implements REQ-xxx`` in non-test ``frontend/src/**/*.ts(x)`` files).
5. JUnit XML from ``pytest --junitxml`` and from the Vitest JUnit reporter.
6. Optional risk register (``docs/risk/risk-register.md``): every table row that starts with
   ``RISK-xxx`` is a known risk, so risks without a linked requirement are visible.
7. System and manual test records (Sprint 4) — ``docs/test/results/TC-*.md``. System tests
   (load, soak, fault injection) and manual tests (usability walkthrough, laptop chart test)
   have no JUnit result, so each run is recorded in a Markdown file that starts with::

       ---
       tc: TC-018
       req: [REQ-018]            <- inline list; a "- REQ-xxx" block list is accepted too
       level: system             <- system | manual
       result: PASS              <- PASS | FAIL
       date: 2026-12-13
       commit: 03893c2           <- commit under test
       executed_by: Bahadır Duran
       partial: false            <- optional, default false
       ---

   A PASS record counts like a passing non-partial test of every listed requirement, a FAIL
   record like a failing test. ``# comments`` and quotes are allowed. A malformed record (also one
   with an unknown key, e.g. ``partal``) is
   ignored with a warning, and makes ``--fail-on-failing`` exit with 2.

``(partial)`` marks a test that verifies only part of a requirement's acceptance criteria
(convention A8.3, closes RSK-12): for example a UI-only check of REQ-007 or a short smoke
check of a performance requirement.

Status of a requirement (first matching rule wins)
--------------------------------------------------
- ``NO TEST``          no test references the requirement;
- ``FAILING``          at least one of its tests (pytest or Vitest) failed or errored;
- ``NOT IMPLEMENTED``  tests exist but no ``Implements`` tag references the requirement;
- ``OK``               every test with an expected result passed and at least one of them
                       is **non-partial**;
- ``PARTIAL``          every test with an expected result passed, but all of them are partial —
                       never counted as OK;
- ``OK (frontend, not in JUnit)``  no ``--vitest-junit`` was given and only non-partial
                       Vitest tests reference it (v0 behaviour, kept for local runs);
- ``NO RESULT``        a test has no passing result (no JUnit file, test missing from it, or
                       skipped). RCM-010: a requirement is never reported as verified while one
                       of its tests was not actually run.

"Expected result": pytest tests and test records always; Vitest tests only when
``--vitest-junit`` is given.
"""
from __future__ import annotations

import argparse
import ast
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from collections import Counter
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path

REQ_HEADING = re.compile(r"^###\s+(REQ-\d{3})\b\s*[—–-]?\s*(.*)$")
ANY_HEADING = re.compile(r"^#{1,3}\s")
PRIORITY_ROW = re.compile(r"^\|\s*Priority\s*\|\s*([^|]*?)\s*\|")
RISKS_ROW = re.compile(r"^\|\s*Related risks\s*\|([^|]*)\|")
REGISTER_ROW = re.compile(r"^\|\s*\**\s*(RISK-\d{3})\b")
RISK_ID = re.compile(r"RISK-\d{3}")
REQ_ID = re.compile(r"REQ-\d{3}")
REQ_LIST = r"REQ-\d{3}(?:\s*,\s*REQ-\d{3})*"
TAG = rf"(TC-\d{{3}})\s*/\s*({REQ_LIST})\s*(\(partial\))?\s*:"
TEST_TAG = re.compile(rf"^\s*{TAG}")
PY_IMPLEMENTS = re.compile(rf"^\s*#\s*Implements\s+({REQ_LIST})")
TS_IMPLEMENTS = re.compile(rf"^\s*//\s*Implements\s+({REQ_LIST})")
# it("TC-xxx / REQ-xxx: title") — group 1 quote, group 2 the full title, then the tag groups.
VITEST_CALL = re.compile(
    rf"""\b(?:it|test)(?:\.\w+)*\s*\(\s*(['"`])(\s*{TAG}(?:\\.|(?!\1).)*)\1"""
)
PRIORITIES = ("Must", "Should", "Optional", "Reserved")

# System and manual test records (docs/test/results/TC-*.md)
RECORD_GLOB = "TC-*.md"
RECORD_REQUIRED = ("tc", "req", "level", "result", "date", "commit", "executed_by")
RECORD_OPTIONAL = ("partial",)
RECORD_LEVELS = ("system", "manual")
TC_ONLY = re.compile(r"TC-\d{3}")
REQ_ONLY = re.compile(r"REQ-\d{3}")
DATE_ONLY = re.compile(r"\d{4}-\d{2}-\d{2}")
COMMIT_ONLY = re.compile(r"[0-9a-f]{7,40}")
RECORD_KEY = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")

PASSED, FAILED, SKIPPED = "passed", "failed", "skipped"
RECORD_RESULTS = {"PASS": PASSED, "FAIL": FAILED}
STATUS_OK = "OK"
STATUS_PARTIAL = "PARTIAL"
STATUS_OK_FRONTEND = "OK (frontend, not in JUnit)"
STATUS_FAILING = "FAILING"
STATUS_NO_TEST = "NO TEST"
STATUS_NOT_IMPLEMENTED = "NOT IMPLEMENTED"
STATUS_NO_RESULT = "NO RESULT"
STATUS_ORDER = (
    STATUS_OK,
    STATUS_PARTIAL,
    STATUS_OK_FRONTEND,
    STATUS_FAILING,
    STATUS_NO_TEST,
    STATUS_NOT_IMPLEMENTED,
    STATUS_NO_RESULT,
)


@dataclass
class Requirement:
    """One ``### REQ-xxx`` block of the SRS."""

    req_id: str
    priority: str = "Unknown"
    risks: list[str] = field(default_factory=list)
    title: str = ""

    @property
    def reserved(self) -> bool:
        """True for an intentionally unused ID such as REQ-021."""
        return self.priority == "Reserved"


class RecordError(ValueError):
    """A system/manual test record whose front matter does not follow the format."""


@dataclass
class TestRecord:
    """Front matter of one ``docs/test/results/TC-*.md`` file (system or manual test run)."""

    path: str  # repository-relative, POSIX separators
    tc_id: str
    req_ids: list[str]
    level: str  # system / manual
    result: str  # PASS / FAIL
    date: str
    commit: str
    executed_by: str
    partial: bool = False

    @property
    def outcome(self) -> str:
        """The record as a test outcome: PASS -> passed, FAIL -> failed."""
        return RECORD_RESULTS[self.result]


@dataclass
class TestCase:
    """A tagged test function (pytest), test title (Vitest) or test record."""

    tc_id: str
    req_ids: list[str]
    path: str  # repository-relative, POSIX separators
    name: str  # function name, ``Class.method``, the Vitest title or "system record"
    kind: str = "pytest"  # "pytest", "vitest" or "record"
    classname: str | None = None  # JUnit classname expected for this test
    outcome: str | None = None  # passed / failed / skipped / None (no result)
    partial: bool = False  # tagged "(partial)": verifies only part of the requirement
    record: TestRecord | None = None  # set for kind "record"

    @property
    def label(self) -> str:
        """Where the test is, for warnings and open items."""
        return self.path if self.record is not None else f"{self.path}::{self.name}"


@dataclass
class Row:
    """One line of the traceability matrix."""

    requirement: Requirement
    implemented_in: list[str]
    tests: list[TestCase]
    status: str

    @property
    def tests_summary(self) -> str:
        """Tests column text, e.g. ``TC-018 ×1 (1 passed, 1 system record)``."""
        return _tests_cell(self.tests)

    def open_reason(self) -> str:
        """Why the requirement is not OK (empty for OK)."""
        tests, status = self.tests, self.status
        if status == STATUS_OK:
            return ""
        if status == STATUS_NO_TEST:
            return "no test, test record or Vitest test references it"
        if status == STATUS_FAILING:
            return "failing: " + _first([t.label for t in tests if t.outcome == FAILED])
        if status == STATUS_NOT_IMPLEMENTED:
            return "tests exist but no 'Implements' tag in the code"
        if status == STATUS_PARTIAL:
            return "only partial tests passed (" + ", ".join(sorted({t.tc_id for t in tests})) + ")"
        if status == STATUS_OK_FRONTEND:
            return "only Vitest tests and no Vitest result file was given"
        return "no passing result for: " + _first([t.label for t in tests if t.outcome != PASSED])


@dataclass
class RiskLink:
    """One RISK → REQ → status chain (ISO 14971 §7.2: is the control verified?)."""

    risk_id: str
    rows: list[Row]

    @property
    def verdict(self) -> str:
        """Verification state of all requirements that control this risk."""
        if not self.rows:
            return "no requirement linked"
        statuses = [r.status for r in self.rows]
        if any(s == STATUS_FAILING for s in statuses):
            return "FAILING"
        if all(s == STATUS_OK for s in statuses):
            return "verified"
        if any(s in (STATUS_OK, STATUS_PARTIAL) for s in statuses):
            return "partially verified"
        return "not verified"


@dataclass
class Report:
    """Everything needed to render ``docs/traceability.md``."""

    rows: list[Row]
    reserved: list[str]
    warnings: list[str]
    junit_path: str | None
    junit_counts: Counter
    generated_at: datetime
    commit: str | None = None
    vitest_path: str | None = None
    vitest_counts: Counter = field(default_factory=Counter)
    register_risks: list[str] = field(default_factory=list)
    records_path: str | None = None
    records: list[TestRecord] = field(default_factory=list)
    record_errors: list[str] = field(default_factory=list)  # "path: reason" of malformed records
    version: str | None = None  # git describe, e.g. v0.3-12-gabc1234

    def must_rows(self) -> list[Row]:
        """Rows of Must requirements."""
        return [r for r in self.rows if r.requirement.priority == "Must"]

    def must_failing(self) -> list[str]:
        """IDs of Must requirements whose tests fail (used by ``--fail-on-failing``)."""
        return [r.requirement.req_id for r in self.must_rows() if r.status == STATUS_FAILING]

    def risk_chain(self) -> list[RiskLink]:
        """RISK → REQ → status for every risk named in the SRS or the risk register."""
        risk_ids = {risk for row in self.rows for risk in row.requirement.risks}
        risk_ids.update(self.register_risks)
        return [
            RiskLink(risk, [row for row in self.rows if risk in row.requirement.risks])
            for risk in sorted(risk_ids)
        ]

    def summary_lines(self) -> list[str]:
        """Human-readable summary, ASCII only (safe for any console encoding)."""
        must = self.must_rows()
        must_ok = sum(1 for r in must if r.status == STATUS_OK)
        must_partial = sum(1 for r in must if r.status == STATUS_PARTIAL)
        counts = Counter(r.status for r in self.rows)
        status_part = ", ".join(f"{s}: {counts[s]}" for s in STATUS_ORDER if counts[s])
        chain = self.risk_chain()
        verified = sum(1 for link in chain if link.verdict == "verified")
        lines = [
            f"{must_ok}/{len(must)} Must requirements fully verified, {must_partial} partially",
            f"{len(self.rows)} requirements evaluated ({status_part})",
            f"{verified}/{len(chain)} risks have all their control requirements fully verified",
        ]
        for label, path, c in (
            ("pytest", self.junit_path, self.junit_counts),
            ("Vitest", self.vitest_path, self.vitest_counts),
        ):
            if path:
                lines.append(
                    f"{label} results from {path}: {c[PASSED]} passed, "
                    f"{c[FAILED]} failed, {c[SKIPPED]} skipped"
                )
            else:
                lines.append(f"No {label} JUnit file given: {label} results unknown")
        if self.records_path:
            results = Counter(r.result for r in self.records)
            line = (
                f"System/manual test records in {self.records_path}: {len(self.records)} "
                f"({results['PASS']} PASS, {results['FAIL']} FAIL)"
            )
            if self.record_errors:
                line += f", {len(self.record_errors)} malformed (ignored)"
            lines.append(line)
        else:
            lines.append("No test record folder given: system/manual test results unknown")
        return lines

    def open_items(self) -> list[tuple[str, str, str]]:
        """Everything that still blocks "all verified": ``(kind, id, detail)`` triples."""
        items: list[tuple[str, str, str]] = []
        for row in self.rows:
            if row.status != STATUS_OK:
                req = row.requirement
                items.append(("Requirement", f"{req.req_id} ({req.priority})", f"{row.status}: {row.open_reason()}"))
        for link in self.risk_chain():
            if link.verdict != "verified":
                reqs = ", ".join(f"{r.requirement.req_id} {r.status}" for r in link.rows) or "–"
                items.append(("Risk", link.risk_id, f"{link.verdict} ({reqs})"))
        for record in self.records:
            if record.result == "FAIL":
                items.append(("Test record", record.tc_id, f"FAIL in {record.path}"))
        for error in self.record_errors:
            items.append(("Malformed record", "–", error))
        for warning in self.warnings:
            items.append(("Warning", "–", warning))
        return items


# ---------------------------------------------------------------------------
# Parsing
# ---------------------------------------------------------------------------


def _ids(text: str, pattern: re.Pattern[str] = REQ_ID) -> list[str]:
    """Unique IDs in order of appearance."""
    return list(dict.fromkeys(pattern.findall(text)))


def _first(items: list[str], limit: int = 2) -> str:
    """At most ``limit`` items, comma separated, with the number of the rest."""
    shown = ", ".join(items[:limit])
    return shown + (f" and {len(items) - limit} more" if len(items) > limit else "")


def _rel(path: Path, root: Path) -> str:
    """Repository-relative POSIX path."""
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:  # outside the repository: never leak a local absolute path
        return path.name


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def parse_srs(srs_path: Path) -> dict[str, Requirement]:
    """Collect requirement IDs with priority and related risks from the SRS."""
    requirements: dict[str, Requirement] = {}
    current: Requirement | None = None
    for line in _read(srs_path).splitlines():
        heading = REQ_HEADING.match(line)
        if heading:
            req_id = heading.group(1)
            current = requirements.setdefault(req_id, Requirement(req_id))
            # "Ingestion latency *(new in v2.0)*" -> "Ingestion latency"
            current.title = re.sub(r"\s*\*\([^)]*\)\*\s*$", "", heading.group(2)).strip()
            continue
        if ANY_HEADING.match(line):
            current = None
            continue
        if current is None:
            continue
        priority = PRIORITY_ROW.match(line)
        if priority:
            value = priority.group(1).strip()
            current.priority = next(
                (p for p in PRIORITIES if value.lower().startswith(p.lower())), "Unknown"
            )
            continue
        risks = RISKS_ROW.match(line)
        if risks:
            current.risks = _ids(risks.group(1), RISK_ID)
    return dict(sorted(requirements.items()))


def parse_risk_register(register_path: Path) -> list[str]:
    """RISK IDs that start a table row of the risk register (one row per risk)."""
    found = [m.group(1) for line in _read(register_path).splitlines() if (m := REGISTER_ROW.match(line))]
    return sorted(set(found))


def _unquote(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
        return value[1:-1].strip()
    return value


def _front_matter(text: str) -> dict[str, str | list[str]]:
    """Read the simple YAML subset of a record's front matter (``key: value`` lines).

    Supported: ``# comments``, quoted values, inline lists ``[a, b]`` (kept as text here) and
    block lists (``key:`` followed by ``- item`` lines). Anything else is a RecordError.
    """
    lines = text.lstrip("﻿").splitlines()
    if not lines or lines[0].strip() != "---":
        raise RecordError("the file does not start with a '---' front-matter line")
    values: dict[str, str | list[str]] = {}
    key: str | None = None
    for number, raw in enumerate(lines[1:], start=2):
        if raw.strip() == "---":
            return values
        line = re.sub(r"(^|\s)#.*$", "", raw).rstrip()  # YAML comment
        if not line.strip():
            continue
        stripped = line.strip()
        if stripped == "-" or stripped.startswith("- "):
            target = values.get(key) if key is not None else None
            if not isinstance(target, list):
                raise RecordError(f"line {number}: list item without a list key")
            target.append(_unquote(stripped[1:]))
            continue
        name, sep, value = line.partition(":")
        name = name.strip()
        if not sep or not RECORD_KEY.fullmatch(name):
            raise RecordError(f"line {number}: expected 'key: value', got {raw.strip()!r}")
        if name in values:
            raise RecordError(f"line {number}: key '{name}' is given twice")
        key = name
        values[name] = [] if not value.strip() else _unquote(value)
    raise RecordError("the front matter is not closed by a second '---' line")


def parse_test_record(path: Path, root: Path) -> TestRecord:
    """Parse and check one ``TC-*.md`` record; raise RecordError with the reason."""
    values = _front_matter(_read(path))
    # A misspelled optional key ("partal: true") must not turn a partial run into a full one.
    unknown = [k for k in values if k not in RECORD_REQUIRED + RECORD_OPTIONAL]
    if unknown:
        allowed = ", ".join(RECORD_REQUIRED + RECORD_OPTIONAL)
        raise RecordError(f"unknown key: {', '.join(unknown)} (allowed: {allowed})")
    missing = [k for k in RECORD_REQUIRED if not values.get(k)]
    if missing:
        raise RecordError(f"missing or empty: {', '.join(missing)}")
    scalar = {k: v for k, v in values.items() if isinstance(v, str)}
    lists = [k for k in RECORD_REQUIRED if k != "req" and k not in scalar]
    if lists:
        raise RecordError(f"must be a single value: {', '.join(lists)}")

    tc_id = scalar["tc"]
    if not TC_ONLY.fullmatch(tc_id):
        raise RecordError(f"tc '{tc_id}' is not of the form TC-xxx")
    req_value = values["req"]
    if isinstance(req_value, str):
        text = req_value.strip()
        if text.startswith("[") != text.endswith("]"):
            raise RecordError(f"req '{req_value}' has unbalanced brackets")
        items = text.strip("[]").split(",")
    else:
        items = req_value
    req_ids = [_unquote(item) for item in items if item.strip()]
    if not req_ids or any(not REQ_ONLY.fullmatch(r) for r in req_ids):
        raise RecordError(f"req must list REQ-xxx IDs, got {req_value!r}")
    level = scalar["level"].lower()
    if level not in RECORD_LEVELS:
        raise RecordError(f"level '{scalar['level']}' is not one of {' | '.join(RECORD_LEVELS)}")
    result = scalar["result"].upper()
    if result not in RECORD_RESULTS:
        raise RecordError(f"result '{scalar['result']}' is not PASS or FAIL")
    run_date = scalar["date"]
    try:
        if not DATE_ONLY.fullmatch(run_date):
            raise ValueError(run_date)
        date.fromisoformat(run_date)
    except ValueError:
        raise RecordError(f"date '{run_date}' is not a date YYYY-MM-DD") from None
    commit = scalar["commit"].lower()
    if not COMMIT_ONLY.fullmatch(commit):
        raise RecordError(f"commit '{scalar['commit']}' is not a git commit hash (7-40 hex digits)")
    partial = scalar.get("partial", "false").lower()
    if partial not in ("true", "false"):
        raise RecordError(f"partial '{scalar['partial']}' is not true or false")
    return TestRecord(
        path=_rel(path, root),
        tc_id=tc_id,
        req_ids=list(dict.fromkeys(req_ids)),
        level=level,
        result=result,
        date=run_date,
        commit=commit,
        executed_by=scalar["executed_by"],
        partial=partial == "true",
    )


def scan_test_records(records_dir: Path, root: Path) -> tuple[list[TestRecord], list[str]]:
    """All valid records of the folder and the ``"path: reason"`` of each malformed one."""
    records: list[TestRecord] = []
    errors: list[str] = []
    for path in sorted(records_dir.glob(RECORD_GLOB)):
        if not path.is_file():
            continue
        try:
            records.append(parse_test_record(path, root))
        except RecordError as exc:
            errors.append(f"{_rel(path, root)}: {exc}")
    return records, errors


def record_tests(records: list[TestRecord]) -> list[TestCase]:
    """Test records as test cases with a fixed outcome (PASS -> passed, FAIL -> failed)."""
    return [
        TestCase(
            tc_id=r.tc_id,
            req_ids=r.req_ids,
            path=r.path,
            name=f"{r.level} record",
            kind="record",
            outcome=r.outcome,
            partial=r.partial,
            record=r,
        )
        for r in records
    ]


def _tag(docstring: str | None) -> tuple[str, list[str], bool] | None:
    if not docstring:
        return None
    first_line = docstring.strip().splitlines()[0]
    match = TEST_TAG.match(first_line)
    if not match:
        return None
    return match.group(1), _ids(match.group(2)), match.group(3) is not None


def _is_test_function(node: ast.AST) -> bool:
    return isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef) and node.name.startswith(
        "test"
    )


def scan_pytest_tests(root: Path, warnings: list[str] | None = None) -> list[TestCase]:
    """Read ``TC-xxx / REQ-xxx`` tags from the docstrings of pytest tests in ``tests/``."""
    tests: list[TestCase] = []
    tests_dir = root / "tests"
    if not tests_dir.is_dir():
        return tests
    for path in sorted(tests_dir.rglob("*.py")):
        rel = _rel(path, root)
        try:
            tree = ast.parse(_read(path), filename=rel)
        except SyntaxError as exc:
            if warnings is not None:
                warnings.append(f"{rel}: not parsed ({exc.msg}, line {exc.lineno})")
            continue
        module = rel.removesuffix(".py").replace("/", ".")
        candidates: list[tuple[str | None, ast.AST]] = []
        for node in tree.body:
            if _is_test_function(node):
                candidates.append((None, node))
            elif isinstance(node, ast.ClassDef) and node.name.startswith("Test"):
                candidates.extend((node.name, item) for item in node.body if _is_test_function(item))
        for class_name, func in candidates:
            tag = _tag(ast.get_docstring(func))  # type: ignore[arg-type]
            if tag is None:
                continue
            tc_id, req_ids, partial = tag
            tests.append(
                TestCase(
                    tc_id=tc_id,
                    req_ids=req_ids,
                    path=rel,
                    name=f"{class_name}.{func.name}" if class_name else func.name,  # type: ignore[attr-defined]
                    kind="pytest",
                    classname=f"{module}.{class_name}" if class_name else module,
                    partial=partial,
                )
            )
    return tests


def _unescape(title: str) -> str:
    return re.sub(r"\\(.)", r"\1", title)


def scan_vitest_tests(root: Path) -> list[TestCase]:
    """Find Vitest tests whose title starts with ``TC-xxx / REQ-xxx:`` in ``frontend/src``."""
    tests: list[TestCase] = []
    src = root / "frontend" / "src"
    if not src.is_dir():
        return tests
    files = sorted({*src.rglob("*.test.ts"), *src.rglob("*.test.tsx")})
    for path in files:
        rel = _rel(path, root)
        for match in VITEST_CALL.finditer(_read(path)):
            tests.append(
                TestCase(
                    tc_id=match.group(3),
                    req_ids=_ids(match.group(4)),
                    path=rel,
                    name=_unescape(match.group(2).strip()),
                    kind="vitest",
                    classname=rel.removeprefix("frontend/"),  # Vitest uses frontend-relative paths
                    partial=match.group(5) is not None,
                )
            )
    return tests


def scan_implementations(root: Path) -> dict[str, list[str]]:
    """Map each REQ ID to the files that carry an ``Implements REQ-xxx`` comment."""
    found: dict[str, set[str]] = {}
    sources: list[tuple[Path, re.Pattern[str]]] = []
    for folder in ("backend", "simulator", "tools"):
        base = root / folder
        if base.is_dir():
            sources += [(p, PY_IMPLEMENTS) for p in base.rglob("*.py")]
    frontend = root / "frontend" / "src"
    if frontend.is_dir():
        for pattern in ("*.ts", "*.tsx"):
            sources += [
                (p, TS_IMPLEMENTS) for p in frontend.rglob(pattern) if ".test." not in p.name
            ]
    for path, pattern in sources:
        rel = _rel(path, root)
        for line in _read(path).splitlines():
            match = pattern.match(line)
            if match:
                for req_id in _ids(match.group(1)):
                    found.setdefault(req_id, set()).add(rel)
    return {req_id: sorted(paths) for req_id, paths in sorted(found.items())}


def _outcome(case: ET.Element) -> str:
    if case.find("failure") is not None or case.find("error") is not None:
        return FAILED
    if case.find("skipped") is not None:
        return SKIPPED
    return PASSED


def _merge(results: dict[tuple[str, str], str], key: tuple[str, str], outcome: str) -> None:
    """Keep the worst outcome per key: failed > passed > skipped."""
    previous = results.get(key)
    if previous == FAILED or (previous == PASSED and outcome == SKIPPED):
        return
    results[key] = outcome


def count_junit(junit_path: Path) -> Counter:
    """Number of passed / failed / skipped test cases as the test runner reports them."""
    return Counter(_outcome(c) for c in ET.parse(junit_path).getroot().iter("testcase"))


def read_junit(junit_path: Path) -> dict[tuple[str, str], str]:
    """Read a pytest JUnit XML file: ``(classname, test name) -> outcome``.

    Parametrized cases (``test_x[a]``, ``test_x[b]``) are merged under ``test_x``:
    any failure makes the test failed, otherwise any pass makes it passed.
    """
    results: dict[tuple[str, str], str] = {}
    for case in ET.parse(junit_path).getroot().iter("testcase"):
        key = (case.get("classname", ""), case.get("name", "").split("[", 1)[0])
        _merge(results, key, _outcome(case))
    return results


def read_vitest_junit(junit_path: Path) -> dict[tuple[str, str], str]:
    """Read a Vitest JUnit file: ``(file, test title) -> outcome``.

    Vitest writes ``name="describe > nested > title"``; only the last part is the title
    written in the source. Equal titles in one file (e.g. ``it.each``) are merged.
    """
    results: dict[tuple[str, str], str] = {}
    for case in ET.parse(junit_path).getroot().iter("testcase"):
        title = case.get("name", "").rsplit(" > ", 1)[-1].strip()
        _merge(results, (case.get("classname", ""), title), _outcome(case))
    return results


def apply_junit(tests: list[TestCase], results: dict[tuple[str, str], str]) -> None:
    """Set ``outcome`` of each pytest test from the JUnit results (unmatched stay ``None``)."""
    for test in tests:
        if test.kind != "pytest" or test.classname is None:
            continue
        func = test.name.rsplit(".", 1)[-1]
        outcome = results.get((test.classname, func))
        if outcome is None:  # e.g. pytest run with a different rootdir
            suffix = "." + test.classname
            outcome = next(
                (o for (cls, name), o in results.items() if name == func and cls.endswith(suffix)),
                None,
            )
        test.outcome = outcome


def apply_vitest_junit(tests: list[TestCase], results: dict[tuple[str, str], str]) -> None:
    """Set ``outcome`` of each Vitest test from the Vitest JUnit results."""
    for test in tests:
        if test.kind != "vitest" or test.classname is None:
            continue
        outcome = results.get((test.classname, test.name))
        if outcome is None:  # Vitest run from another folder: compare the path ending
            outcome = next(
                (
                    o
                    for (cls, title), o in results.items()
                    if title == test.name and (cls.endswith("/" + test.classname) or test.classname.endswith("/" + cls))
                ),
                None,
            )
        test.outcome = outcome


# ---------------------------------------------------------------------------
# Evaluation and output
# ---------------------------------------------------------------------------


# Implements REQ-016
# Controls RISK-010
def evaluate(tests: list[TestCase], implemented_in: list[str], vitest_results: bool = False) -> str:
    """Status of one requirement from its tests and implementation files (see module doc)."""
    if not tests:
        return STATUS_NO_TEST
    if any(t.outcome == FAILED for t in tests):
        return STATUS_FAILING
    if not implemented_in:
        return STATUS_NOT_IMPLEMENTED
    expected = [t for t in tests if t.kind != "vitest" or vitest_results]
    if expected:
        if any(t.outcome != PASSED for t in expected):
            return STATUS_NO_RESULT
        return STATUS_OK if any(not t.partial for t in expected) else STATUS_PARTIAL
    # only Vitest tests and no Vitest result file (local run, v0 behaviour)
    return STATUS_OK_FRONTEND if any(not t.partial for t in tests) else STATUS_NO_RESULT


# Implements REQ-016
def build_report(
    root: Path,
    srs_path: Path,
    junit_path: Path | None = None,
    now: datetime | None = None,
    vitest_junit_path: Path | None = None,
    register_path: Path | None = None,
    records_dir: Path | None = None,
) -> Report:
    """Parse all inputs and evaluate every requirement of the SRS."""
    warnings: list[str] = []
    requirements = parse_srs(srs_path)
    records: list[TestRecord] = []
    record_errors: list[str] = []
    if records_dir is not None:
        records, record_errors = scan_test_records(records_dir, root)
        for record in records:
            if not Path(record.path).name.startswith(record.tc_id):
                warnings.append(f"{record.path}: file name does not start with {record.tc_id}")
    tests = scan_pytest_tests(root, warnings) + scan_vitest_tests(root) + record_tests(records)
    implementations = scan_implementations(root)

    junit_counts: Counter = Counter()
    if junit_path is not None:
        junit_counts = count_junit(junit_path)
        apply_junit(tests, read_junit(junit_path))
    vitest_counts: Counter = Counter()
    if vitest_junit_path is not None:
        vitest_counts = count_junit(vitest_junit_path)
        apply_vitest_junit(tests, read_vitest_junit(vitest_junit_path))
    for test in tests:
        if test.kind == "record":
            continue
        given = junit_path if test.kind == "pytest" else vitest_junit_path
        if given is not None and test.outcome is None:
            warnings.append(f"{test.label}: not found in the {test.kind} JUnit file")

    for test in tests:
        unknown = [r for r in test.req_ids if r not in requirements]
        if unknown:
            warnings.append(f"{test.label}: unknown {', '.join(unknown)}")
        if test.tc_id.replace("TC-", "REQ-") not in test.req_ids:
            warnings.append(f"{test.label}: {test.tc_id} does not verify a REQ with the same number")
    for req_id, paths in implementations.items():
        if req_id not in requirements:
            warnings.append(f"Implements tag for unknown {req_id} in {', '.join(paths)}")
    for req in requirements.values():
        if not req.reserved and req.priority == "Unknown":
            warnings.append(f"{req.req_id}: no valid Priority row in the SRS")

    rows: list[Row] = []
    reserved: list[str] = []
    for req in requirements.values():
        if req.reserved:
            reserved.append(req.req_id)
            continue
        req_tests = [t for t in tests if req.req_id in t.req_ids]
        impl = implementations.get(req.req_id, [])
        rows.append(Row(req, impl, req_tests, evaluate(req_tests, impl, vitest_junit_path is not None)))

    register_risks = parse_risk_register(register_path) if register_path is not None else []
    return Report(
        rows=rows,
        reserved=reserved,
        warnings=warnings,
        junit_path=_rel(junit_path, root) if junit_path else None,
        junit_counts=junit_counts,
        generated_at=now or datetime.now(UTC),
        commit=_git(root, "rev-parse", "--short", "HEAD"),
        vitest_path=_rel(vitest_junit_path, root) if vitest_junit_path else None,
        vitest_counts=vitest_counts,
        register_risks=register_risks,
        records_path=_rel(records_dir, root) if records_dir is not None else None,
        records=records,
        record_errors=record_errors,
        version=_git(root, "describe", "--tags", "--always", "--dirty"),
    )


def _git(root: Path, *args: str) -> str | None:
    """Output of a read-only git command in ``root`` (None outside a repository)."""
    try:
        result = subprocess.run(
            ["git", *args],
            cwd=root,
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return result.stdout.strip() or None


def _cell(text: str) -> str:
    return text.replace("|", "\\|")


def _tests_cell(tests: list[TestCase]) -> str:
    if not tests:
        return "–"
    per_tc = Counter(t.tc_id for t in tests)
    parts = [f"{tc} ×{n}" for tc, n in sorted(per_tc.items())]
    outcomes = Counter(t.outcome or "no result" for t in tests)
    detail = [f"{outcomes[o]} {o}" for o in (PASSED, FAILED, SKIPPED, "no result") if outcomes[o]]
    partial = sum(1 for t in tests if t.partial)
    if partial:
        detail.append(f"{partial} partial")
    frontend = sum(1 for t in tests if t.kind == "vitest")
    if frontend:
        detail.append(f"{frontend} frontend")
    for level in RECORD_LEVELS:
        records = sum(1 for t in tests if t.record is not None and t.record.level == level)
        if records:
            detail.append(f"{records} {level} record" + ("s" if records > 1 else ""))
    return f"{', '.join(parts)} ({', '.join(detail)})"


def _status_cell(status: str) -> str:
    return status if status in (STATUS_OK, STATUS_OK_FRONTEND) else f"**{status}**"


# Implements REQ-016
def render_markdown(report: Report) -> str:
    """Render the traceability matrix as Markdown."""
    stamp = report.generated_at.astimezone(UTC).strftime("%Y-%m-%d %H:%M:%S UTC")
    out = [
        "# MediTrace — Traceability matrix",
        "",
        "> **Generated file — do not edit by hand.** Produced by the Compliance Reporter v1 "
        "(ARC-009, REQ-016) with `python -m tools.trace.trace`. Sources: `docs/SRS.md`, "
        "`# Implements REQ-xxx` tags, `TC-xxx / REQ-xxx` test tags, the pytest and Vitest "
        "JUnit results, the system/manual test records and the risk register.",
        "",
        f"- Generated: {stamp}",
        f"- Source commit: `{report.commit}`" if report.commit else "- Source commit: unknown",
        f"- pytest results: `{report.junit_path}`" if report.junit_path else "- pytest results: none given",
        f"- Vitest results: `{report.vitest_path}`" if report.vitest_path else "- Vitest results: none given",
        f"- Test records: `{report.records_path}`" if report.records_path else "- Test records: none given",
        "",
        "## Summary",
        "",
        *[f"- {line}" for line in report.summary_lines()],
        "",
        "## Matrix",
        "",
        "| REQ | Priority | Risks | Implemented in | Tests | Status |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for row in report.rows:
        req = row.requirement
        risks = ", ".join(req.risks) or "–"
        impl = "<br>".join(f"`{p}`" for p in row.implemented_in) or "–"
        out.append(
            f"| {req.req_id} | {req.priority} | {_cell(risks)} | {impl} | "
            f"{_cell(_tests_cell(row.tests))} | {_status_cell(row.status)} |"
        )
    if report.reserved:
        out += ["", f"Reserved IDs (not evaluated): {', '.join(report.reserved)}."]
    out += [
        "",
        "## Risk control verification (RISK → REQ → status)",
        "",
        "Shows for every risk whether the requirements that implement its control measures are "
        "verified by passing tests (ISO 14971 §7.2). A residual risk may only be lowered when its "
        "verdict is *verified*.",
        "",
        "| Risk | Requirements (status) | Verdict |",
        "| --- | --- | --- |",
    ]
    for link in report.risk_chain():
        reqs = ", ".join(f"{r.requirement.req_id} {r.status}" for r in link.rows) or "–"
        verdict = link.verdict if link.verdict == "verified" else f"**{link.verdict}**"
        out.append(f"| {link.risk_id} | {_cell(reqs)} | {verdict} |")
    out += [
        "",
        "## Status legend",
        "",
        "| Status | Meaning |",
        "| --- | --- |",
        "| OK | All tests passed and at least one of them is not partial |",
        "| PARTIAL | Tests passed, but all of them are tagged `(partial)`: only part of the "
        "acceptance criteria is verified — not counted as verified |",
        "| OK (frontend, not in JUnit) | No Vitest result file was given; only Vitest tests "
        "reference the requirement (local runs only) |",
        "| FAILING | At least one test failed or errored |",
        "| NO TEST | No test references the requirement |",
        "| NOT IMPLEMENTED | Tests exist but no `Implements REQ-xxx` tag in the code |",
        "| NO RESULT | Tests exist but no passing result is available "
        "(not run, skipped or missing from the JUnit file) — RCM-010 |",
        "",
        "A system or manual test record (`docs/test/results/TC-*.md`) counts like one test: "
        "`result: PASS` like a passing non-partial test, `result: FAIL` like a failing test.",
        "",
        "## System and manual test records",
        "",
    ]
    if report.records:
        out += [
            "| Record | TC | Requirements | Level | Result | Date | Commit | Executed by |",
            "| --- | --- | --- | --- | --- | --- | --- | --- |",
        ]
        for rec in report.records:
            result = rec.result if rec.result == "PASS" else f"**{rec.result}**"
            if rec.partial:
                result += " (partial)"
            out.append(
                f"| `{_cell(rec.path)}` | {rec.tc_id} | {', '.join(rec.req_ids)} | {rec.level} | "
                f"{result} | {rec.date} | `{rec.commit}` | {_cell(rec.executed_by)} |"
            )
    elif report.records_path:
        out.append(f"No `{RECORD_GLOB}` record in `{report.records_path}` yet.")
    else:
        out.append("No record folder given.")
    if report.record_errors:
        out += ["", "Malformed records (ignored):", "", *[f"- {_cell(e)}" for e in report.record_errors]]
    out += ["", "## Tagged tests", ""]
    tagged = [r for r in report.rows if r.tests]
    all_tests = sorted(
        {id(t): t for r in tagged for t in r.tests if t.kind != "record"}.values(),
        key=lambda t: (t.path, t.name),
    )
    if all_tests:
        out += ["| Test | Tag | Result |", "| --- | --- | --- |"]
        for t in all_tests:
            result = t.outcome or ("not in JUnit" if t.kind == "vitest" else "no result")
            tag = f"{t.tc_id} / {', '.join(t.req_ids)}" + (" (partial)" if t.partial else "")
            name = t.name if t.kind == "pytest" else t.name.split(":", 1)[-1].strip()
            out.append(f"| `{_cell(t.path)}::{_cell(name)}` | {tag} | {result} |")
    else:
        out.append("No tagged tests found.")
    if report.warnings:
        out += ["", "## Warnings", "", *[f"- {_cell(w)}" for w in report.warnings]]
    out.append("")
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    """CLI entry point; see the module docstring for the exit codes."""
    default_root = Path(__file__).resolve().parents[2]
    parser = argparse.ArgumentParser(description="MediTrace Compliance Reporter v1 (ARC-009)")
    parser.add_argument("--root", type=Path, default=default_root, help="repository root")
    parser.add_argument("--srs", type=Path, default=None, help="SRS file (default docs/SRS.md)")
    parser.add_argument("--out", type=Path, default=None, help="output (default docs/traceability.md)")
    parser.add_argument("--junit", type=Path, default=None, help="pytest JUnit XML result file")
    parser.add_argument("--vitest-junit", type=Path, default=None, help="Vitest JUnit XML result file")
    parser.add_argument(
        "--risk-register",
        type=Path,
        default=None,
        help="risk register (default docs/risk/risk-register.md if it exists)",
    )
    parser.add_argument(
        "--records",
        type=Path,
        default=None,
        help="folder of system/manual test records TC-*.md (default docs/test/results if it exists)",
    )
    parser.add_argument(
        "--pdf",
        type=Path,
        default=None,
        help="also write the compliance report PDF (needs: pip install -r tools/requirements.txt)",
    )
    parser.add_argument(
        "--fail-on-failing",
        action="store_true",
        help="exit 1 when a Must requirement is FAILING (used in CI)",
    )
    args = parser.parse_args(argv)
    strict: bool = args.fail_on_failing
    error_code = 2 if strict else 0
    level = "ERROR" if strict else "WARNING"

    root: Path = args.root
    srs = args.srs or root / "docs" / "SRS.md"
    out = args.out or root / "docs" / "traceability.md"
    register = args.risk_register or root / "docs" / "risk" / "risk-register.md"
    records_dir: Path | None = args.records or root / "docs" / "test" / "results"
    try:
        if not srs.is_file():
            print(f"ERROR: SRS not found: {srs}")
            return error_code
        results: dict[str, Path | None] = {"junit": args.junit, "vitest-junit": args.vitest_junit}
        for option, path in results.items():
            if path is not None and not path.is_file():
                print(f"{level}: --{option} file not found: {path}")
                if strict:
                    return error_code
                results[option] = None
        if not records_dir.is_dir():
            if args.records is not None:  # an explicitly given folder must exist
                print(f"{level}: --records folder not found: {records_dir}")
                if strict:
                    return error_code
            records_dir = None
        report = build_report(
            root,
            srs,
            results["junit"],
            vitest_junit_path=results["vitest-junit"],
            register_path=register if register.is_file() else None,
            records_dir=records_dir,
        )
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(render_markdown(report), encoding="utf-8", newline="\n")
        pdf_written = False
        if args.pdf is not None:
            try:
                import reportlab  # noqa: F401 - tool-only SOUP, tools/requirements.txt

                from tools.trace import pdf as pdf_report
            except ImportError as exc:  # ReportLab not installed
                print(f"{level}: --pdf needs ReportLab (pip install -r tools/requirements.txt): {exc}")
                if strict:
                    return error_code
            else:
                pdf_report.write_pdf(report, root, args.pdf)
                pdf_written = True
    except Exception as exc:  # noqa: BLE001 - reported, exit code decided below
        print(f"ERROR: compliance reporter failed: {exc!r}")
        return error_code
    for line in report.summary_lines():
        print(line)
    if report.warnings:
        print(f"{len(report.warnings)} warning(s), see {_rel(out, root)}")
    print(f"Written: {_rel(out, root)}")
    if pdf_written:
        print(f"Written: {_rel(args.pdf, root)}")
    for error in report.record_errors:
        print(f"{level}: malformed test record {error}")
    if report.record_errors and strict:
        return 2
    failing = report.must_failing()
    if failing:
        print(f"FAILING Must requirements: {', '.join(failing)}")
        if strict:
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
