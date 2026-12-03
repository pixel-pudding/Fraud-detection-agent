"""Phase 6: the verification gate, the compiler and the Report Integrity Invariant."""
from __future__ import annotations

from pvfic.agents.backends import MockBackend
from pvfic.claims.schemas import Verdict
from pvfic.compile.compiler import ReportLine
from pvfic.compile.invariant import audit
from pvfic.eval.faults import DEFAULT_RATES
from pvfic.pipeline import run_case


def test_clean_run_satisfies_the_invariant(snapshot, first_case):
    run = run_case(snapshot, first_case, MockBackend())
    assert run.violations == []
    assert run.report.findings


def test_only_verified_and_cited_claims_are_published(snapshot, first_case):
    run = run_case(snapshot, first_case, MockBackend(seed=9,
                                                     faults={f: 0.6 for f in DEFAULT_RATES}))
    assert run.violations == []
    for line in run.report.findings:
        assert run.results[line.claim_id].verdict == Verdict.VERIFIED
        assert run.checks[line.claim_id].ok


def test_every_injected_fault_is_blocked(snapshot):
    from pvfic.pipeline import list_cases

    blocked = injected = 0
    for case in list_cases(snapshot, limit=6):
        run = run_case(snapshot, case["case_id"],
                       MockBackend(seed=4, faults={f: 0.5 for f in DEFAULT_RATES}))
        injected += run.stats["faults_injected"]
        blocked += run.stats["faults_blocked"]
        assert run.violations == []
    assert injected > 0
    assert blocked == injected


def test_auditor_catches_a_number_it_did_not_compute(snapshot, first_case):
    """Negative control: the audit must fail when the prose is tampered with."""
    run = run_case(snapshot, first_case, MockBackend())
    forged = ReportLine("Total inbound value was USD 7,654,321.99. [TXN-FAKE-0001]",
                        run.report.findings[0].claim_id, "AGGREGATE")
    run.report.findings.append(forged)
    violations = audit(run.report, run.claims, run.results, run.checks, run.contradictions)
    assert any(v.rule == "I2" for v in violations)


def test_withheld_evidence_is_disclosed_not_hidden(snapshot, first_case):
    run = run_case(snapshot, first_case,
                   MockBackend(seed=4, faults={f: 0.7 for f in DEFAULT_RATES}))
    assert len(run.report.withheld) == run.stats["withheld"]
    if run.report.withheld:
        assert "EVIDENCE WITHHELD" in run.report.as_text()


def test_contradictions_are_disclosed_in_the_file(snapshot):
    from pvfic.pipeline import list_cases

    for case in list_cases(snapshot, limit=8):
        run = run_case(snapshot, case["case_id"], MockBackend())
        assert len(run.report.contradictions) == len(run.contradictions)
        assert run.violations == []


def test_ledger_is_written_and_valid(snapshot, first_case, tmp_path):
    ledger_path = tmp_path / "ledger.jsonl"
    run = run_case(snapshot, first_case, MockBackend(), ledger_path=ledger_path)
    assert ledger_path.exists()
    from pvfic.ledger.ledger import validate_chain

    assert validate_chain(ledger_path).valid
    assert run.report.ledger_head
