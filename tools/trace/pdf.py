"""Compliance report PDF (ARC-009, REQ-016 full scope, release criterion 5) — PLN-21.

``python -m tools.trace.trace --pdf compliance-report.pdf`` writes, from the same report as
``docs/traceability.md``:

1. a title page (project, version / commit, generation time, verification summary);
2. the IEC 62304 Class B activity summary (clause -> evidence document, checked to exist);
3. the traceability matrix;
4. the RISK -> REQ -> status chain;
5. the test results, including the system and manual test records;
6. the open items.

ReportLab is a tool-only SOUP item pinned in ``tools/requirements.txt``. It runs in CI and on
developer machines, never at runtime. It is imported inside :func:`write_pdf`, so the activity
summary below works with the standard library alone (and is unit-tested without ReportLab).
This module does not import ``trace`` (which may run as ``__main__``); it only reads the
attributes of the report object.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from xml.sax.saxutils import escape

# Same values as trace.STATUS_OK and RiskLink.verdict.
OK = "OK"
VERIFIED = "verified"

GREEN, AMBER, RED, GREY = "#dff0d8", "#fcf3cf", "#f5c6c6", "#ececec"
FILL = {
    "OK": GREEN,
    "PASS": GREEN,
    "verified": GREEN,
    "present": GREEN,
    "missing": RED,
    "PARTIAL": AMBER,
    "partially verified": AMBER,
    "FAILING": RED,
    "FAIL": RED,
}


@dataclass(frozen=True)
class Activity:
    """One IEC 62304 activity and the repository files that are its evidence."""

    clause: str
    activity: str
    how: str
    evidence: tuple[str, ...]


# IEC 62304:2006+A1:2015, software safety class B; tailoring as in SDP §1.3.
ACTIVITIES: tuple[Activity, ...] = (
    Activity(
        "4.1",
        "Quality management system",
        "Tailored: lightweight QA instead of ISO 13485 (PR review with 1 approval, CI, issue templates)",
        ("docs/SDP.md", ".github/ISSUE_TEMPLATE/bug_report.yml"),
    ),
    Activity(
        "4.2",
        "Risk management (ISO 14971)",
        "Risk management plan, risk register (S × P, RCM, residual risk) and risk management report",
        ("docs/risk/risk-management-plan.md", "docs/risk/risk-register.md", "docs/risk/risk-management-report.md"),
    ),
    Activity("4.3", "Software safety classification", "Class B with rationale (SDP §1.3)", ("docs/SDP.md",)),
    Activity("5.1", "Software development planning", "Software Development Plan", ("docs/SDP.md",)),
    Activity(
        "5.2",
        "Software requirements analysis",
        "SRS with acceptance criteria and IEEE 29148 quality check",
        ("docs/SRS.md",),
    ),
    Activity(
        "5.3",
        "Software architectural design",
        "Components ARC-001 – ARC-009, ADRs, database schema, SOUP list (§5.3.3, §5.3.4)",
        (
            "docs/architecture/adr-001-blind-index.md",
            "docs/architecture/adr-002-auth-audit.md",
            "docs/architecture/database-schema.md",
            "docs/architecture/soup.md",
        ),
    ),
    Activity(
        "5.4",
        "Software detailed design",
        "§5.4.1 units identified per component; §5.4.2+ (Class C) tailored out",
        ("docs/architecture/database-schema.md", "backend/app/ingestion", "backend/app/alarm"),
    ),
    Activity(
        "5.5",
        "Unit implementation and verification",
        "pytest and Vitest unit tests, coverage gates in CI, independent PR reviews",
        ("tests", "frontend/src", ".github/workflows/ci.yml", "docs/test/test-plan.md"),
    ),
    Activity(
        "5.6",
        "Integration and integration testing",
        "API integration tests on SQLite and PostgreSQL in CI",
        ("tests", ".github/workflows/ci.yml"),
    ),
    Activity(
        "5.7",
        "Software system testing",
        "System and manual test records: load, fault injection, soak, usability, chart test",
        ("docs/test/test-plan.md", "docs/test/results"),
    ),
    Activity(
        "5.8",
        "Software release",
        "Release notes with known anomalies, tag v1.0, this report and the matrix",
        ("docs/release-notes-v1.0.md", "docs/traceability.md"),
    ),
    Activity("6", "Software maintenance", "Tailored out: no deployment after the course (SDP §1.3)", ("docs/SDP.md",)),
    Activity(
        "7",
        "Software risk management",
        "Risk register, hazard log (ARC-004), RISK → REQ → status chain (section 3)",
        ("docs/risk/risk-register.md", "backend/app/hazard"),
    ),
    Activity(
        "8",
        "Configuration management",
        "Git tags, protected main (ruleset), pinned SOUP for runtime and tools",
        ("docs/SDP.md", "docs/architecture/soup.md", "backend/requirements.txt", "tools/requirements.txt"),
    ),
    Activity(
        "9",
        "Software problem resolution",
        "Bug / anomaly issues with verifying tests, problems in the report notes",
        (".github/ISSUE_TEMPLATE/bug_report.yml", "docs/reports"),
    ),
)


def _present(path: Path) -> bool:
    """A file exists, or a folder exists and is not empty."""
    if path.is_dir():
        return any(path.iterdir())
    return path.is_file()


def activity_summary(root: Path) -> list[tuple[Activity, list[tuple[str, bool]]]]:
    """Every activity with its evidence paths and whether each one exists in ``root``."""
    return [(a, [(p, _present(root / p)) for p in a.evidence]) for a in ACTIVITIES]


# ---------------------------------------------------------------------------
# Rendering (ReportLab)
# ---------------------------------------------------------------------------

# Fallback for the built-in Helvetica (WinAnsi): characters it cannot show.
_WINANSI = str.maketrans(
    {"ı": "i", "İ": "I", "ş": "s", "Ş": "S", "ğ": "g", "Ğ": "G", "→": "->", "≤": "<=", "≥": ">="}
)


def _font_candidates() -> list[tuple[Path, Path]]:
    windows = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
    dejavu = Path("/usr/share/fonts/truetype/dejavu")
    return [
        (dejavu / "DejaVuSans.ttf", dejavu / "DejaVuSans-Bold.ttf"),  # ubuntu-latest (CI)
        (windows / "segoeui.ttf", windows / "segoeuib.ttf"),
        (windows / "arial.ttf", windows / "arialbd.ttf"),
        (
            Path("/System/Library/Fonts/Supplemental/Arial.ttf"),
            Path("/System/Library/Fonts/Supplemental/Arial Bold.ttf"),
        ),
    ]


def _register_fonts() -> tuple[str, str, bool]:
    """A Unicode TrueType font (Turkish names, →, ≤) or Helvetica with an ASCII fallback."""
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    for regular, bold in _font_candidates():
        if not regular.is_file():
            continue
        try:
            pdfmetrics.registerFont(TTFont("MT-Regular", str(regular)))
            pdfmetrics.registerFont(TTFont("MT-Bold", str(bold if bold.is_file() else regular)))
        except Exception:  # noqa: BLE001 - unreadable font file: try the next one
            continue
        return "MT-Regular", "MT-Bold", True
    return "Helvetica", "Helvetica-Bold", False


# Implements REQ-016
def write_pdf(report, root: Path, out: Path, *, compress: bool = True) -> int:  # noqa: ANN001
    """Write the compliance report PDF; return the number of pages."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    regular, bold, unicode_font = _register_fonts()

    def plain(value: object) -> str:
        value = str(value).replace("₂", "2")
        if not unicode_font:
            value = value.translate(_WINANSI).encode("cp1252", "replace").decode("cp1252")
        return value

    def text(value: object) -> str:  # Paragraph markup
        return escape(plain(value))

    styles = {
        "title": ParagraphStyle("title", fontName=bold, fontSize=28, leading=34, spaceAfter=4),
        "subtitle": ParagraphStyle(
            "subtitle", fontName=regular, fontSize=16, leading=21, spaceAfter=14, textColor=colors.HexColor("#40505f")
        ),
        "h1": ParagraphStyle("h1", fontName=bold, fontSize=14, leading=18, spaceBefore=4, spaceAfter=6),
        "h2": ParagraphStyle("h2", fontName=bold, fontSize=11, leading=14, spaceBefore=6, spaceAfter=4),
        "body": ParagraphStyle("body", fontName=regular, fontSize=9, leading=12, spaceAfter=4),
        "bullet": ParagraphStyle("bullet", fontName=regular, fontSize=9, leading=12, leftIndent=12, bulletIndent=3),
        "cell": ParagraphStyle("cell", fontName=regular, fontSize=7, leading=8.6),
        "head": ParagraphStyle("head", fontName=bold, fontSize=7, leading=8.6),
        "path": ParagraphStyle("path", fontName=regular, fontSize=6.3, leading=7.8),
    }

    def para(value: object, style: str = "cell") -> Paragraph:
        return Paragraph(text(value), styles[style])

    def lines(values: list[str], style: str = "cell") -> Paragraph:
        return Paragraph("<br/>".join(text(v) for v in values) or "–", styles[style])

    def table(header: list[str], rows: list[list[object]], widths: list[float], fill_col: int | None = None) -> Table:
        data = [[para(h, "head") for h in header]]
        data += [[c if isinstance(c, Paragraph) else para(c) for c in row] for row in rows]
        style = [
            ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#9aa5b1")),
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#dde5ee")),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 3),
            ("RIGHTPADDING", (0, 0), (-1, -1), 3),
            ("TOPPADDING", (0, 0), (-1, -1), 2),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
        ]
        if fill_col is not None:
            for i, row in enumerate(rows, start=1):
                key = str(row[fill_col])
                fill = FILL.get(key) or FILL.get(key.split(" ")[0]) or GREY
                style.append(("BACKGROUND", (fill_col, i), (fill_col, i), colors.HexColor(fill)))
        result = Table(data, colWidths=[w * mm for w in widths], repeatRows=1)
        result.setStyle(TableStyle(style))
        return result

    version = report.version or report.commit or "unknown"
    stamp = report.generated_at.strftime("%Y-%m-%d %H:%M:%S UTC")

    # -- Title page ---------------------------------------------------------
    story: list = [
        Spacer(1, 30 * mm),
        para("MediTrace", "title"),
        para("IEC 62304 compliance report", "subtitle"),
        para("SDS-02 · SEN0421 Software Development with Standards · Istanbul Kültür University · Fall 2026", "body"),
        para("IEC 62304:2006+A1:2015, software safety class B · ISO 14971:2019 · IEEE 1012 · IEEE 29148", "body"),
        Spacer(1, 8 * mm),
        table(
            ["Item", "Value"],
            [
                ["Version", version],
                ["Source commit", report.commit or "unknown"],
                ["Generated", stamp],
                ["Generated by", "Compliance Reporter (ARC-009, REQ-016): python -m tools.trace.trace --pdf"],
                ["pytest results", report.junit_path or "none given"],
                ["Vitest results", report.vitest_path or "none given"],
                ["Test records", report.records_path or "none given"],
            ],
            [40, 140],
        ),
        Spacer(1, 6 * mm),
        para("Verification summary", "h2"),
        *[Paragraph(text(line), styles["bullet"], bulletText="•") for line in report.summary_lines()],
        Spacer(1, 6 * mm),
        para(
            "Built from real test results only (RCM-010): a requirement is OK only when every test with an "
            "expected result passed and at least one of them verifies the full acceptance criteria. Tests "
            "tagged (partial) alone give PARTIAL. System and manual tests count through their records in "
            "docs/test/results. Educational project: simulated data only, no real patient data.",
            "body",
        ),
        PageBreak(),
    ]

    # -- 1. IEC 62304 activities --------------------------------------------
    activity_rows = []
    for activity, evidence in activity_summary(root):
        missing = [p for p, ok in evidence if not ok]
        state = "present" if not missing else f"missing {len(missing)}"
        activity_rows.append(
            [
                activity.clause,
                activity.activity,
                activity.how,
                lines([f"{p}{'' if ok else '  (missing)'}" for p, ok in evidence]),
                state,
            ]
        )
    story += [
        para("1. IEC 62304 Class B activities and evidence", "h1"),
        para(
            "Clause of IEC 62304, how MediTrace applies it (SDP §1.3, §4) and the evidence in the repository. "
            "The Status column is checked automatically: every listed file exists, or the folder is not empty.",
            "body",
        ),
        table(["Clause", "Activity", "How MediTrace applies it", "Evidence", "Status"], activity_rows, [12, 34, 60, 56, 18], 4),
        PageBreak(),
    ]

    # -- 2. Traceability matrix ---------------------------------------------
    matrix_rows = [
        [
            row.requirement.req_id,
            row.requirement.title or "–",
            row.requirement.priority,
            ", ".join(row.requirement.risks) or "–",
            lines(row.implemented_in, "path"),
            row.tests_summary,
            row.status,
        ]
        for row in report.rows
    ]
    story += [
        para("2. Traceability matrix (REQ → implementation → tests → status)", "h1"),
        para(
            "Generated from docs/SRS.md, the 'Implements REQ-xxx' tags, the TC/REQ test tags, the pytest and "
            "Vitest JUnit results and the test records — the same data as docs/traceability.md."
            + (f" Reserved IDs (not evaluated): {', '.join(report.reserved)}." if report.reserved else ""),
            "body",
        ),
        table(
            ["REQ", "Requirement", "Priority", "Risks", "Implemented in", "Tests", "Status"],
            matrix_rows,
            [15, 30, 12, 18, 47, 38, 20],
            6,
        ),
        PageBreak(),
    ]

    # -- 3. Risk chain ------------------------------------------------------
    risk_rows = [
        [link.risk_id, ", ".join(f"{r.requirement.req_id} {r.status}" for r in link.rows) or "–", link.verdict]
        for link in report.risk_chain()
    ]
    story += [
        para("3. Risk control verification (RISK → REQ → status)", "h1"),
        para(
            "For every risk of the SRS and the risk register: the requirements that implement its control "
            "measures and their verification status (ISO 14971 §7.2). The residual risk evaluation itself is "
            "in the risk management report.",
            "body",
        ),
        table(["Risk", "Control requirements (status)", "Verdict"], risk_rows, [18, 127, 35], 2),
        Spacer(1, 6 * mm),
    ]

    # -- 4. Test results ----------------------------------------------------
    result_lines = []
    for label, path, counts in (
        ("pytest", report.junit_path, report.junit_counts),
        ("Vitest", report.vitest_path, report.vitest_counts),
    ):
        if path:
            result_lines.append(
                f"{label} ({path}): {counts['passed']} passed, {counts['failed']} failed, {counts['skipped']} skipped"
            )
        else:
            result_lines.append(f"{label}: no JUnit result file given — results unknown")
    story += [
        para("4. Test results", "h1"),
        *[Paragraph(text(line), styles["bullet"], bulletText="•") for line in result_lines],
        para("System and manual test records", "h2"),
    ]
    if report.records:
        record_rows = [
            [
                r.tc_id,
                ", ".join(r.req_ids),
                r.level,
                r.result + (" (partial)" if r.partial else ""),
                r.date,
                r.commit,
                r.executed_by,
                r.path,
            ]
            for r in report.records
        ]
        story.append(
            table(
                ["TC", "Requirements", "Level", "Result", "Date", "Commit", "Executed by", "Record"],
                record_rows,
                [13, 24, 13, 15, 17, 15, 27, 56],
                3,
            )
        )
    else:
        story.append(para("No system or manual test record found.", "body"))
    if report.record_errors:
        story += [
            para("Malformed records (ignored)", "h2"),
            *[Paragraph(text(e), styles["bullet"], bulletText="•") for e in report.record_errors],
        ]
    story.append(PageBreak())

    # -- 5. Open items ------------------------------------------------------
    items = report.open_items()
    story.append(para("5. Open items", "h1"))
    if items:
        story += [
            para(
                "Requirements that are not OK, risks whose controls are not fully verified, failed or malformed "
                "test records and reporter warnings. Each must be closed or listed as a known limitation in the "
                "release notes.",
                "body",
            ),
            table(["Kind", "ID", "Detail"], [list(i) for i in items], [26, 26, 128]),
        ]
    else:
        story.append(para("No open items: every requirement is OK and every risk control is verified.", "body"))

    def footer(canvas, doc) -> None:  # noqa: ANN001
        canvas.saveState()
        canvas.setFont(regular, 7)
        canvas.setFillColor(colors.HexColor("#5b6773"))
        canvas.drawString(15 * mm, 9 * mm, plain(f"MediTrace — IEC 62304 compliance report · {version} · {stamp}"))
        canvas.drawRightString(A4[0] - 15 * mm, 9 * mm, f"Page {doc.page}")
        canvas.restoreState()

    out.parent.mkdir(parents=True, exist_ok=True)
    doc = SimpleDocTemplate(
        str(out),
        pagesize=A4,
        leftMargin=15 * mm,
        rightMargin=15 * mm,
        topMargin=15 * mm,
        bottomMargin=16 * mm,
        title="MediTrace — IEC 62304 compliance report",
        author="MediTrace team (Compliance Reporter, ARC-009)",
        subject=f"Traceability and verification evidence, {version}",
        creator="tools/trace/pdf.py",
        pageCompression=1 if compress else 0,
    )
    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return doc.page
