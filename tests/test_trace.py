"""Unit tests for the Compliance Reporter v1 (ARC-009, IEEE 1012 integrity level 2)."""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from datetime import UTC, datetime  # noqa: E402
from textwrap import dedent  # noqa: E402

import pytest  # noqa: E402

from tools.trace import pdf, trace  # noqa: E402

SAMPLE_SRS = dedent(
    """\
    # SRS

    ## 3. Requirements

    Mentions of REQ-099 outside a block are ignored.

    ### REQ-001 — Simulation

    | Attribute | Value |
    | --- | --- |
    | Priority | Must |
    | Related risks | – |

    ### REQ-002 — Plausibility check

    | Attribute | Value |
    | --- | --- |
    | Statement | Text that mentions RISK-009 is not a risk link. |
    | Priority | Must |
    | Related risks | RISK-002, RISK-005 |

    ### REQ-014 — Chart

    | Attribute | Value |
    | --- | --- |
    | Priority | Should |
    | Related risks | – |

    ### REQ-017 — Trend alert

    | Attribute | Value |
    | --- | --- |
    | Priority | Optional |
    | Related risks | – |

    ### REQ-021 — Reserved

    | Attribute | Value |
    | --- | --- |
    | Priority | Reserved |

    ## 4. Traceability
    | Priority | Must |
    """
)

SAMPLE_TESTS = dedent(
    '''\
    def test_plausibility_hr_350():
        """TC-002 / REQ-002: HR 350 is marked invalid.

        More text that mentions REQ-001 must not create a link.
        """


    def test_two_requirements():
        """TC-002 / REQ-002, REQ-014: one test may verify more than one requirement."""


    def test_without_tag():
        """Just a smoke test, no traceability tag."""


    def test_without_docstring():
        pass


    def helper_not_a_test():
        """TC-001 / REQ-001: not collected because the name does not start with test."""


    class TestGroup:
        def test_in_class(self):
            """TC-014 / REQ-014: tests inside Test* classes are read as well."""
    '''
)

BACKEND_SOURCE = dedent(
    """\
    # Implements REQ-002
    # Controls RISK-002
    def validate(reading):
        return True

    # Not tagged "Implements REQ-001" on purpose
    """
)


def make_repo(tmp_path: Path) -> Path:
    """Create a tiny fake repository with an SRS, one test file and one source file."""
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "SRS.md").write_text(SAMPLE_SRS, encoding="utf-8")
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_sample.py").write_text(SAMPLE_TESTS, encoding="utf-8")
    source_dir = tmp_path / "backend" / "app" / "ingestion"
    source_dir.mkdir(parents=True)
    (source_dir / "validation.py").write_text(BACKEND_SOURCE, encoding="utf-8")
    return tmp_path


def write_junit(path: Path, cases: dict[str, str]) -> Path:
    """Write a minimal pytest-style JUnit XML file; ``cases`` maps name -> outcome."""
    body = []
    for name, outcome in cases.items():
        inner = {
            "passed": "",
            "failed": '<failure message="assert False">trace</failure>',
            "skipped": '<skipped message="later" />',
        }[outcome]
        classname = "tests.test_sample.TestGroup" if name == "test_in_class" else "tests.test_sample"
        body.append(f'<testcase classname="{classname}" name="{name}" time="0.01">{inner}</testcase>')
    path.write_text(
        '<?xml version="1.0" encoding="utf-8"?><testsuites><testsuite name="pytest">'
        + "".join(body)
        + "</testsuite></testsuites>",
        encoding="utf-8",
    )
    return path


def rows_by_id(report: trace.Report) -> dict[str, trace.Row]:
    return {row.requirement.req_id: row for row in report.rows}


ALL_PASS = {
    "test_plausibility_hr_350": "passed",
    "test_two_requirements": "passed",
    "test_without_tag": "passed",
    "test_without_docstring": "passed",
    "test_in_class": "passed",
}


def test_srs_ids_priorities_and_risks_are_parsed(tmp_path):
    """TC-016 / REQ-016: requirement IDs, priorities and related risks are parsed from a sample SRS."""
    repo = make_repo(tmp_path)
    reqs = trace.parse_srs(repo / "docs" / "SRS.md")

    assert list(reqs) == ["REQ-001", "REQ-002", "REQ-014", "REQ-017", "REQ-021"]
    assert reqs["REQ-001"].priority == "Must"
    assert reqs["REQ-014"].priority == "Should"
    assert reqs["REQ-017"].priority == "Optional"
    assert reqs["REQ-021"].reserved
    assert reqs["REQ-002"].risks == ["RISK-002", "RISK-005"]
    assert reqs["REQ-001"].risks == []


def test_tags_are_read_from_test_docstrings_untagged_ignored(tmp_path):
    """TC-016 / REQ-016: TC/REQ tags come from the first docstring line; untagged tests are ignored."""
    repo = make_repo(tmp_path)
    tests = trace.scan_pytest_tests(repo)

    found = {t.name: (t.tc_id, t.req_ids) for t in tests}
    assert found == {
        "test_plausibility_hr_350": ("TC-002", ["REQ-002"]),
        "test_two_requirements": ("TC-002", ["REQ-002", "REQ-014"]),
        "TestGroup.test_in_class": ("TC-014", ["REQ-014"]),
    }
    assert {t.classname for t in tests} == {"tests.test_sample", "tests.test_sample.TestGroup"}


def test_implements_tags_are_collected_per_requirement(tmp_path):
    """TC-016 / REQ-016: '# Implements REQ-xxx' comments map requirements to source files."""
    repo = make_repo(tmp_path)

    assert trace.scan_implementations(repo) == {
        "REQ-002": ["backend/app/ingestion/validation.py"]
    }


def test_must_requirement_without_test_is_no_test(tmp_path):
    """TC-016 / REQ-016: a Must requirement that no test references is reported as NO TEST."""
    repo = make_repo(tmp_path)
    junit = write_junit(tmp_path / "report.xml", ALL_PASS)
    report = trace.build_report(repo, repo / "docs" / "SRS.md", junit)
    rows = rows_by_id(report)

    assert rows["REQ-001"].status == trace.STATUS_NO_TEST
    assert rows["REQ-017"].status == trace.STATUS_NO_TEST
    assert rows["REQ-002"].status == trace.STATUS_OK
    assert rows["REQ-014"].status == trace.STATUS_NOT_IMPLEMENTED
    assert "REQ-021" not in rows and report.reserved == ["REQ-021"]
    assert report.summary_lines()[0] == "1/2 Must requirements fully verified, 0 partially"


def test_failing_test_in_junit_makes_requirement_failing(tmp_path):
    """TC-016 / REQ-016: one failing test in the JUnit file makes the requirement FAILING."""
    repo = make_repo(tmp_path)
    junit = write_junit(tmp_path / "report.xml", {**ALL_PASS, "test_two_requirements": "failed"})
    rows = rows_by_id(trace.build_report(repo, repo / "docs" / "SRS.md", junit))

    assert rows["REQ-002"].status == trace.STATUS_FAILING
    assert rows["REQ-014"].status == trace.STATUS_FAILING


def test_no_junit_or_skipped_test_is_never_reported_ok(tmp_path):
    """TC-016 / REQ-016: (RCM-010) without a real passing result a requirement is not shown as OK."""
    repo = make_repo(tmp_path)
    without_results = rows_by_id(trace.build_report(repo, repo / "docs" / "SRS.md"))
    junit = write_junit(tmp_path / "report.xml", {**ALL_PASS, "test_plausibility_hr_350": "skipped"})
    with_skip = rows_by_id(trace.build_report(repo, repo / "docs" / "SRS.md", junit))

    assert without_results["REQ-002"].status == trace.STATUS_NO_RESULT
    assert with_skip["REQ-002"].status == trace.STATUS_NO_RESULT


def test_parametrized_cases_are_merged_and_any_failure_wins(tmp_path):
    """TC-016 / REQ-016: parametrized JUnit cases test_x[a], test_x[b] count as one test; a failure wins."""
    junit = tmp_path / "report.xml"
    junit.write_text(
        "<testsuite>"
        '<testcase classname="tests.test_a" name="test_x[a]" />'
        '<testcase classname="tests.test_a" name="test_x[b]"><failure /></testcase>'
        '<testcase classname="tests.test_a" name="test_x[c]" />'
        '<testcase classname="tests.test_a" name="test_y"><error /></testcase>'
        "</testsuite>",
        encoding="utf-8",
    )

    assert trace.read_junit(junit) == {
        ("tests.test_a", "test_x"): trace.FAILED,
        ("tests.test_a", "test_y"): trace.FAILED,
    }
    assert trace.count_junit(junit) == {trace.PASSED: 2, trace.FAILED: 2}


def test_frontend_vitest_names_count_as_tests(tmp_path):
    """TC-016 / REQ-016: Vitest names 'TC-xxx / REQ-xxx: ...' are counted as frontend tests."""
    repo = make_repo(tmp_path)
    src = repo / "frontend" / "src"
    src.mkdir(parents=True)
    (src / "Chart.tsx").write_text("// Implements REQ-001\nexport const Chart = () => null;\n", encoding="utf-8")
    (src / "Chart.test.tsx").write_text(
        'describe("chart", () => {\n'
        '  it("TC-001 / REQ-001: renders one point per reading", () => {});\n'
        "  it('no tag here', () => {});\n"
        "});\n",
        encoding="utf-8",
    )
    rows = rows_by_id(trace.build_report(repo, repo / "docs" / "SRS.md"))

    assert [t.kind for t in rows["REQ-001"].tests] == ["vitest"]
    assert rows["REQ-001"].status == trace.STATUS_OK_FRONTEND


def test_markdown_output_and_cli_exit_code(tmp_path, capsys):
    """TC-016 / REQ-016: the CLI writes the matrix table, summary and timestamp and exits with 0."""
    repo = make_repo(tmp_path)
    junit = write_junit(tmp_path / "report.xml", ALL_PASS)
    out = repo / "docs" / "traceability.md"

    exit_code = trace.main(["--root", str(repo), "--junit", str(junit), "--out", str(out)])
    text = out.read_text(encoding="utf-8")

    assert exit_code == 0
    assert "| REQ | Priority | Risks | Implemented in | Tests | Status |" in text
    assert "| REQ-001 | Must | – | – | – | **NO TEST** |" in text
    assert "1/2 Must requirements fully verified, 0 partially" in text
    assert "Generated: " in text and " UTC" in text
    assert "1/2 Must requirements fully verified, 0 partially" in capsys.readouterr().out


def test_cli_exits_zero_even_when_srs_is_missing(tmp_path, capsys):
    """TC-016 / REQ-016: without --fail-on-failing a missing SRS is reported but the exit code stays 0."""
    assert trace.main(["--root", str(tmp_path)]) == 0
    assert "SRS not found" in capsys.readouterr().out


def test_generation_time_is_utc(tmp_path):
    """TC-016 / REQ-016: the generation timestamp is written in UTC (shared convention)."""
    repo = make_repo(tmp_path)
    fixed = datetime(2026, 11, 14, 9, 30, tzinfo=UTC)
    report = trace.build_report(repo, repo / "docs" / "SRS.md", now=fixed)

    assert "Generated: 2026-11-14 09:30:00 UTC" in trace.render_markdown(report)


# ---------------------------------------------------------------------------
# v1 (Sprint 3): PARTIAL, Vitest results, --fail-on-failing, RISK chain
# ---------------------------------------------------------------------------

PARTIAL_TESTS = dedent(
    '''\
    def test_partial_only():
        """TC-001 / REQ-001 (partial): only part of the acceptance criteria."""


    def test_partial_for_two():
        """TC-002 / REQ-002, REQ-014 (partial): the partial tag applies to all listed requirements."""
    '''
)

VITEST_SOURCE = (
    "describe('alarms', () => {\n"
    "  it('TC-001 / REQ-001: full frontend check', () => {});\n"
    '  it("TC-014 / REQ-014 (partial): UI part only", () => {});\n'
    "  it('TC-014 / REQ-014: title with \\'quote\\' inside', () => {});\n"
    "});\n"
)


def add_partial_tests(repo: Path) -> None:
    """Add a test file with (partial) tags and an Implements tag for REQ-001 and REQ-014."""
    (repo / "tests" / "test_partial.py").write_text(PARTIAL_TESTS, encoding="utf-8")
    (repo / "backend" / "app" / "more.py").write_text(
        "# Implements REQ-001, REQ-014\ndef f():\n    pass\n", encoding="utf-8"
    )


def write_cases(path: Path, cases: list[tuple[str, str, str]]) -> Path:
    """Write a JUnit file from (classname, name, outcome) triples."""
    inner = {"passed": "", "failed": "<failure>x</failure>", "skipped": "<skipped />"}
    body = "".join(f'<testcase classname="{c}" name="{n}">{inner[o]}</testcase>' for c, n, o in cases)
    path.write_text(f"<testsuites><testsuite>{body}</testsuite></testsuites>", encoding="utf-8")
    return path


def partial_junit(path: Path, partial_outcome: str = "passed") -> Path:
    """JUnit file: all sample tests pass, plus the two partial tests."""
    cases = [("tests.test_sample", n, o) for n, o in ALL_PASS.items() if n != "test_in_class"]
    cases += [
        ("tests.test_sample.TestGroup", "test_in_class", "passed"),
        ("tests.test_partial", "test_partial_only", partial_outcome),
        ("tests.test_partial", "test_partial_for_two", "passed"),
    ]
    return write_cases(path, cases)


def test_partial_tag_is_parsed_from_docstring(tmp_path):
    """TC-016 / REQ-016: '(partial)' after the IDs marks a partial test for every listed REQ."""
    repo = make_repo(tmp_path)
    add_partial_tests(repo)
    tests = {t.name: t for t in trace.scan_pytest_tests(repo)}

    assert tests["test_partial_only"].partial and tests["test_partial_only"].req_ids == ["REQ-001"]
    assert tests["test_partial_for_two"].partial
    assert tests["test_partial_for_two"].req_ids == ["REQ-002", "REQ-014"]
    assert not tests["test_plausibility_hr_350"].partial


def test_partial_only_requirement_is_partial_never_ok(tmp_path):
    """TC-016 / REQ-016: (RCM-010) a requirement whose passing tests are all partial is PARTIAL."""
    repo = make_repo(tmp_path)
    add_partial_tests(repo)
    report = trace.build_report(repo, repo / "docs" / "SRS.md", partial_junit(tmp_path / "r.xml"))

    assert rows_by_id(report)["REQ-001"].status == trace.STATUS_PARTIAL
    assert report.summary_lines()[0] == "1/2 Must requirements fully verified, 1 partially"


def test_partial_plus_full_passing_test_is_ok(tmp_path):
    """TC-016 / REQ-016: a partial test next to a passing non-partial test gives OK."""
    repo = make_repo(tmp_path)
    add_partial_tests(repo)
    rows = rows_by_id(trace.build_report(repo, repo / "docs" / "SRS.md", partial_junit(tmp_path / "r.xml")))

    assert rows["REQ-002"].status == trace.STATUS_OK  # 2 full + 1 partial test, all passed
    assert rows["REQ-014"].status == trace.STATUS_OK  # TestGroup.test_in_class is a full test


def test_failing_partial_test_makes_requirement_failing(tmp_path):
    """TC-016 / REQ-016: a failing partial test is still a failure: FAILING."""
    repo = make_repo(tmp_path)
    add_partial_tests(repo)
    junit = partial_junit(tmp_path / "r.xml", partial_outcome="failed")

    assert rows_by_id(trace.build_report(repo, repo / "docs" / "SRS.md", junit))["REQ-001"].status == (
        trace.STATUS_FAILING
    )


def make_vitest_repo(tmp_path: Path) -> Path:
    """Sample repository with one Vitest file and an Implements tag in TypeScript."""
    repo = make_repo(tmp_path)
    src = repo / "frontend" / "src" / "lib"
    src.mkdir(parents=True)
    (src / "alarms.ts").write_text("// Implements REQ-001, REQ-014\nexport {};\n", encoding="utf-8")
    (src / "alarms.test.ts").write_text(VITEST_SOURCE, encoding="utf-8")
    return repo


def test_vitest_junit_results_are_matched_by_file_and_title(tmp_path):
    """TC-016 / REQ-016: Vitest JUnit results (name 'describe > title') give real pass/fail."""
    repo = make_vitest_repo(tmp_path)
    vitest = write_cases(
        tmp_path / "vitest-report.xml",
        [
            ("src/lib/alarms.test.ts", "alarms &gt; TC-001 / REQ-001: full frontend check", "passed"),
            ("src/lib/alarms.test.ts", "alarms &gt; TC-014 / REQ-014 (partial): UI part only", "passed"),
            ("src/lib/alarms.test.ts", "alarms &gt; TC-014 / REQ-014: title with 'quote' inside", "failed"),
        ],
    )
    junit = write_junit(tmp_path / "report.xml", ALL_PASS)
    report = trace.build_report(repo, repo / "docs" / "SRS.md", junit, vitest_junit_path=vitest)
    rows = rows_by_id(report)
    outcomes = {t.name: t.outcome for t in rows["REQ-014"].tests if t.kind == "vitest"}

    assert [t.outcome for t in rows["REQ-001"].tests] == [trace.PASSED]
    assert rows["REQ-001"].status == trace.STATUS_OK
    assert outcomes == {
        "TC-014 / REQ-014 (partial): UI part only": trace.PASSED,
        "TC-014 / REQ-014: title with 'quote' inside": trace.FAILED,
    }
    assert rows["REQ-014"].status == trace.STATUS_FAILING
    assert "Vitest results from vitest-report.xml: 2 passed, 1 failed, 0 skipped" in report.summary_lines()


def test_vitest_test_missing_from_junit_is_no_result(tmp_path):
    """TC-016 / REQ-016: with a Vitest file, a Vitest test without a result is NO RESULT, not OK."""
    repo = make_vitest_repo(tmp_path)
    vitest = write_cases(tmp_path / "vitest-report.xml", [])
    rows = rows_by_id(trace.build_report(repo, repo / "docs" / "SRS.md", vitest_junit_path=vitest))

    assert rows["REQ-001"].status == trace.STATUS_NO_RESULT


def test_fail_on_failing_exit_codes(tmp_path, capsys):
    """TC-016 / REQ-016: --fail-on-failing exits 1 for a FAILING Must requirement, 0 otherwise."""
    repo = make_repo(tmp_path)
    ok = write_junit(tmp_path / "ok.xml", ALL_PASS)
    bad = write_junit(tmp_path / "bad.xml", {**ALL_PASS, "test_plausibility_hr_350": "failed"})
    should_only = write_junit(tmp_path / "should.xml", {**ALL_PASS, "test_in_class": "failed"})
    out = ["--root", str(repo), "--out", str(tmp_path / "t.md")]

    assert trace.main([*out, "--junit", str(ok), "--fail-on-failing"]) == 0
    assert trace.main([*out, "--junit", str(bad), "--fail-on-failing"]) == 1
    assert "FAILING Must requirements: REQ-002" in capsys.readouterr().out
    assert trace.main([*out, "--junit", str(bad)]) == 0  # default off
    assert trace.main([*out, "--junit", str(should_only), "--fail-on-failing"]) == 0  # REQ-014 is Should


def test_fail_on_failing_rejects_missing_inputs(tmp_path, capsys):
    """TC-016 / REQ-016: (RCM-010) in strict mode a missing SRS or result file exits 2, CI cannot pass blind."""
    repo = make_repo(tmp_path)
    out = ["--root", str(repo), "--out", str(tmp_path / "t.md"), "--fail-on-failing"]

    assert trace.main([*out, "--junit", str(tmp_path / "missing.xml")]) == 2
    assert trace.main(["--root", str(tmp_path / "empty"), "--fail-on-failing"]) == 2
    assert "not found" in capsys.readouterr().out


def test_risk_chain_shows_verification_per_risk(tmp_path):
    """TC-016 / REQ-016: the RISK -> REQ -> status chain is reported; register-only risks are flagged."""
    repo = make_repo(tmp_path)
    (repo / "docs" / "risk").mkdir()
    register = repo / "docs" / "risk" / "risk-register.md"
    register.write_text(
        "| Risk | x |\n| --- | --- |\n| RISK-002 | a |\n| **RISK-011** *(new)* | b |\n", encoding="utf-8"
    )
    skipped = write_junit(tmp_path / "report.xml", {**ALL_PASS, "test_two_requirements": "skipped"})
    report = trace.build_report(repo, repo / "docs" / "SRS.md", skipped, register_path=register)
    chain = {link.risk_id: link for link in report.risk_chain()}
    text = trace.render_markdown(report)

    assert sorted(chain) == ["RISK-002", "RISK-005", "RISK-011"]
    assert chain["RISK-011"].verdict == "no requirement linked"
    assert chain["RISK-002"].verdict == "not verified"  # REQ-002 has a skipped test: NO RESULT
    assert "| RISK-002 | REQ-002 NO RESULT | **not verified** |" in text
    assert "0/3 risks have all their control requirements fully verified" in report.summary_lines()

    ok = trace.build_report(repo, repo / "docs" / "SRS.md", write_junit(tmp_path / "ok.xml", ALL_PASS))
    assert trace.RiskLink("RISK-002", [rows_by_id(ok)["REQ-002"]]).verdict == "verified"


# ---------------------------------------------------------------------------
# Sprint 4 (PLN-21): system/manual test records and the compliance report PDF
# ---------------------------------------------------------------------------

RECORD = dedent(
    """\
    tc: TC-001
    req: [REQ-001]
    level: system          # system | manual
    result: PASS           # PASS | FAIL
    date: 2026-12-13
    commit: 03893c2        # commit under test
    executed_by: Bahadır Duran
    """
)


def write_record(folder: Path, name: str, front: str = RECORD, body: str = "\n**Environment:** CI\n") -> Path:
    """Write one docs/test/results/TC-*.md record with the given front matter."""
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    path.write_text(f"---\n{front}---\n{body}", encoding="utf-8")
    return path


def records_report(repo: Path, junit: Path) -> trace.Report:
    return trace.build_report(
        repo, repo / "docs" / "SRS.md", junit, records_dir=repo / "docs" / "test" / "results"
    )


def test_pass_record_turns_partial_into_ok(tmp_path):
    """TC-016 / REQ-016: a PASS system record counts like a passing full test: PARTIAL becomes OK."""
    repo = make_repo(tmp_path)
    add_partial_tests(repo)
    junit = partial_junit(tmp_path / "r.xml")
    assert rows_by_id(records_report(repo, junit))["REQ-001"].status == trace.STATUS_PARTIAL

    write_record(repo / "docs" / "test" / "results", "TC-001-simulator-soak.md")
    report = records_report(repo, junit)
    row = rows_by_id(report)["REQ-001"]
    text = trace.render_markdown(report)

    assert row.status == trace.STATUS_OK
    assert row.requirement.title == "Simulation"
    assert row.tests_summary == "TC-001 ×2 (2 passed, 1 partial, 1 system record)"
    assert "TC-001 ×2 (2 passed, 1 partial, 1 system record) | OK |" in text
    assert (
        "| `docs/test/results/TC-001-simulator-soak.md` | TC-001 | REQ-001 | system | PASS | "
        "2026-12-13 | `03893c2` | Bahadır Duran |" in text
    )
    assert "System/manual test records in docs/test/results: 1 (1 PASS, 0 FAIL)" in report.summary_lines()


def test_fail_record_makes_requirement_failing(tmp_path, capsys):
    """TC-016 / REQ-016: a FAIL record counts like a failing test: FAILING, strict run exits 1."""
    repo = make_repo(tmp_path)
    results = repo / "docs" / "test" / "results"
    write_record(results, "TC-002-fault-injection.md", RECORD.replace("TC-001", "TC-002").replace("REQ-001", "REQ-002").replace("PASS ", "FAIL "))
    junit = write_junit(tmp_path / "report.xml", ALL_PASS)
    report = records_report(repo, junit)

    assert rows_by_id(report)["REQ-002"].status == trace.STATUS_FAILING
    assert ("Test record", "TC-002", "FAIL in docs/test/results/TC-002-fault-injection.md") in report.open_items()
    args = ["--root", str(repo), "--junit", str(junit), "--out", str(tmp_path / "t.md"), "--fail-on-failing"]
    assert trace.main(args) == 1
    assert "FAILING Must requirements: REQ-002" in capsys.readouterr().out


def test_record_front_matter_variants_are_accepted(tmp_path):
    """TC-016 / REQ-016: quotes, comments, block lists, case and the optional partial flag are read."""
    folder = tmp_path / "results"
    path = write_record(
        folder,
        "TC-023-laptop-chart.md",
        "# manual run on Mert's laptop\n"
        "tc: 'TC-023'\n"
        "req:\n"
        "  - REQ-023\n"
        '  - "REQ-014"\n'
        "level: Manual\n"
        "result: fail\n"
        'date: "2026-12-12"\n'
        "commit: 03893C2abc\n"
        "executed_by: Mert Eser\n"
        "partial: true\n",
    )
    record = trace.parse_test_record(path, tmp_path)

    assert (record.tc_id, record.req_ids, record.level, record.result) == (
        "TC-023",
        ["REQ-023", "REQ-014"],
        "manual",
        "FAIL",
    )
    assert (record.date, record.commit, record.partial, record.outcome) == (
        "2026-12-12",
        "03893c2abc",
        True,
        trace.FAILED,
    )
    assert record.path == "results/TC-023-laptop-chart.md"


@pytest.mark.parametrize(
    ("text", "reason"),
    [
        ("tc: TC-018\nreq: [REQ-018]\n", "does not start with a '---'"),
        ("---\n" + RECORD, "not closed"),
        ("---\n" + RECORD.replace("result: PASS", "result: passed") + "---\n", "is not PASS or FAIL"),
        ("---\n" + RECORD.replace("result: PASS           # PASS | FAIL\n", "") + "---\n", "missing or empty: result"),
        ("---\n" + RECORD.replace("tc: TC-001", "tc: TC-1") + "---\n", "is not of the form TC-xxx"),
        ("---\n" + RECORD.replace("[REQ-001]", "[REQ-001, RISK-002]") + "---\n", "req must list REQ-xxx"),
        ("---\n" + RECORD.replace("[REQ-001]", "[REQ-001") + "---\n", "unbalanced brackets"),
        ("---\n" + RECORD.replace("level: system", "level: unit") + "---\n", "level 'unit'"),
        ("---\n" + RECORD.replace("2026-12-13", "2026-13-01") + "---\n", "is not a date"),
        ("---\n" + RECORD.replace("03893c2", "HEAD") + "---\n", "is not a git commit hash"),
        ("---\n" + RECORD + "tc: TC-002\n---\n", "is given twice"),
        ("---\n" + RECORD + "just text\n---\n", "expected 'key: value'"),
        ("---\n" + RECORD + "partal: true\n---\n", "unknown key: partal"),
        ("---\n" + RECORD + "partial: yes\n---\n", "is not true or false"),
    ],
)
def test_malformed_record_is_rejected_with_reason(tmp_path, text, reason):
    """TC-016 / REQ-016: a record that does not follow the front-matter format is rejected with the reason."""
    path = tmp_path / "TC-018-x.md"
    path.write_text(text, encoding="utf-8")

    with pytest.raises(trace.RecordError, match=reason):
        trace.parse_test_record(path, tmp_path)


def test_malformed_record_exits_2_in_strict_mode_with_file_name(tmp_path, capsys):
    """TC-016 / REQ-016: (RCM-010) a malformed record is ignored with a warning; strict mode exits 2 naming the file."""
    repo = make_repo(tmp_path)
    write_record(repo / "docs" / "test" / "results", "TC-001-bad.md", RECORD.replace("result: PASS", "result: OK"))
    junit = write_junit(tmp_path / "report.xml", ALL_PASS)
    args = ["--root", str(repo), "--junit", str(junit), "--out", str(tmp_path / "t.md")]

    assert trace.main(args) == 0
    assert "WARNING: malformed test record docs/test/results/TC-001-bad.md: result 'OK'" in capsys.readouterr().out
    assert trace.main([*args, "--fail-on-failing"]) == 2
    assert "ERROR: malformed test record docs/test/results/TC-001-bad.md" in capsys.readouterr().out
    assert "Malformed records (ignored):" in (tmp_path / "t.md").read_text(encoding="utf-8")
    assert trace.main([*args, "--records", str(tmp_path / "nowhere"), "--fail-on-failing"]) == 2


def test_record_for_unknown_requirement_is_reported(tmp_path):
    """TC-016 / REQ-016: a record that names a requirement missing from the SRS is reported as a warning."""
    repo = make_repo(tmp_path)
    write_record(
        repo / "docs" / "test" / "results",
        "TC-099-unknown.md",
        RECORD.replace("TC-001", "TC-099").replace("REQ-001", "REQ-099"),
    )
    report = records_report(repo, write_junit(tmp_path / "report.xml", ALL_PASS))
    expected = "docs/test/results/TC-099-unknown.md: unknown REQ-099"

    assert expected in report.warnings
    assert ("Warning", "–", expected) in report.open_items()
    assert f"- {expected}" in trace.render_markdown(report)


def test_activity_summary_checks_that_evidence_exists(tmp_path):
    """TC-016 / REQ-016: the IEC 62304 activity summary marks evidence files as present or missing."""
    repo = make_repo(tmp_path)  # has docs/SRS.md and tests/, no SDP
    (repo / "docs" / "test" / "results").mkdir(parents=True)  # empty folder is not evidence
    summary = {a.clause: dict(evidence) for a, evidence in pdf.activity_summary(repo)}

    assert [a.clause for a in pdf.ACTIVITIES][:4] == ["4.1", "4.2", "4.3", "5.1"]
    assert summary["5.2"] == {"docs/SRS.md": True}
    assert summary["5.1"] == {"docs/SDP.md": False}
    assert summary["5.7"]["docs/test/results"] is False
    write_record(repo / "docs" / "test" / "results", "TC-001-x.md")
    assert dict(pdf.activity_summary(repo)[9][1])["docs/test/results"] is True


def test_cli_writes_compliance_pdf(tmp_path, capsys):
    """TC-016 / REQ-016: --pdf writes the compliance report PDF (title page, IEC 62304 summary, matrix, risks, results, open items)."""
    pytest.importorskip("reportlab")
    repo = make_repo(tmp_path)
    write_record(repo / "docs" / "test" / "results", "TC-001-simulator-soak.md")
    junit = write_junit(tmp_path / "report.xml", ALL_PASS)
    out_pdf = tmp_path / "out" / "compliance-report.pdf"
    args = ["--root", str(repo), "--junit", str(junit), "--out", str(tmp_path / "t.md"), "--pdf", str(out_pdf)]

    assert trace.main(args) == 0
    data = out_pdf.read_bytes()
    assert data.startswith(b"%PDF-") and data.rstrip().endswith(b"%%EOF")
    assert "Written: " in capsys.readouterr().out
    report = records_report(repo, junit)
    pages = pdf.write_pdf(report, repo, tmp_path / "again.pdf", compress=False)
    assert pages >= 5  # title page, 1. activities, 2. matrix, 3.+4. risks and results, 5. open items
    assert len(re.findall(rb"/Type\s*/Page\b(?!s)", (tmp_path / "again.pdf").read_bytes())) == pages


def test_pdf_without_reportlab_fails_only_in_strict_mode(tmp_path, capsys, monkeypatch):
    """TC-016 / REQ-016: without ReportLab --pdf is reported; strict mode exits 2 (release evidence missing)."""
    monkeypatch.setitem(sys.modules, "reportlab", None)  # import reportlab -> ImportError
    repo = make_repo(tmp_path)
    junit = write_junit(tmp_path / "report.xml", ALL_PASS)
    args = ["--root", str(repo), "--junit", str(junit), "--out", str(tmp_path / "t.md"), "--pdf", str(tmp_path / "c.pdf")]

    assert trace.main(args) == 0
    assert "WARNING: --pdf needs ReportLab" in capsys.readouterr().out
    assert trace.main([*args, "--fail-on-failing"]) == 2
    assert not (tmp_path / "c.pdf").exists()


def test_open_items_list_every_requirement_that_is_not_ok(tmp_path):
    """TC-016 / REQ-016: open items name each non-OK requirement with the reason and each unverified risk."""
    repo = make_repo(tmp_path)
    report = trace.build_report(repo, repo / "docs" / "SRS.md", write_junit(tmp_path / "r.xml", ALL_PASS))
    items = report.open_items()

    assert ("Requirement", "REQ-001 (Must)", "NO TEST: no test, test record or Vitest test references it") in items
    assert ("Requirement", "REQ-014 (Should)", "NOT IMPLEMENTED: tests exist but no 'Implements' tag in the code") in items
    assert not any(i[1].startswith("REQ-002") for i in items)  # OK
    assert ("Risk", "RISK-002", "verified (REQ-002 OK)") not in items
