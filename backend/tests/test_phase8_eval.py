"""Phase 8: fault families, the five-arm benchmark and the repair round."""
from __future__ import annotations

import random

from pvfic.agents.backends import MockBackend
from pvfic.claims.schemas import ClaimType, Verdict
from pvfic.eval import benchmark
from pvfic.eval.faults import FAMILIES, corrupt
from pvfic.pipeline import list_cases, run_case
from pvfic.verify.verifier import verify_claim


def test_each_fault_family_is_rejected(snapshot, first_case):
    """Every family has a matching defence, exercised one family at a time."""
    run = run_case(snapshot, first_case, MockBackend())
    rnd = random.Random(1)
    rejected = {}
    for family in FAMILIES:
        for claim in run.claims:
            corrupted, applied = corrupt(claim, {family: 1.0}, rnd, {})
            if applied != family:
                continue
            result = verify_claim(corrupted, snapshot, run.contradictions, run.results)
            from pvfic.verify.citations import check_citations, publishable

            check = check_citations(corrupted, result)
            if not publishable(corrupted, result, check):
                rejected[family] = result.verdict.value if result else "UNCITED"
                break
    assert set(rejected) == set(FAMILIES), f"families never rejected: {set(FAMILIES) - set(rejected)}"


def test_benchmark_arms_separate_the_gate(snapshot):
    result = benchmark.run(snapshot, fault_rate=0.3, limit=8)
    arms = {row["arm"]: row for row in result["arms"]}
    assert arms["A1_no_verifier"]["unsupported_%"] > 0
    assert arms["A3_verifier"]["unsupported_%"] == 0.0
    assert arms["A4_verifier_repair"]["unsupported_%"] == 0.0
    assert arms["A3_verifier"]["faults_blocked_%"] == 100.0
    assert result["invariant_violations"] == 0


def test_repair_never_weakens_the_gate(snapshot):
    faults = {f: 0.4 for f in FAMILIES}
    for case in list_cases(snapshot, limit=4):
        strict = run_case(snapshot, case["case_id"],
                          MockBackend(seed=7, faults=faults), repair_rounds=0)
        repaired = run_case(snapshot, case["case_id"],
                            MockBackend(seed=7, faults=faults), repair_rounds=1)
        assert len(repaired.report.findings) >= len(strict.report.findings)
        assert strict.violations == [] and repaired.violations == []
        assert repaired.stats["faults_blocked"] == repaired.stats["faults_injected"]


def test_gold_labels_are_never_read_by_the_pipeline(snapshot, first_case):
    """The agents and verifier must not see the answer key."""
    import inspect

    from pvfic import pipeline
    from pvfic.agents import investigators
    from pvfic.evidence import api
    from pvfic.verify import verifier

    for module in (pipeline, investigators, api, verifier):
        source = inspect.getsource(module)
        assert "case_gold_labels" not in source, f"{module.__name__} reads the gold labels"
        assert "gold_typology" not in source, f"{module.__name__} reads the gold labels"
