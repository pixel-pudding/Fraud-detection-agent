"""End-to-end case orchestration.

    plan -> probe -> claim -> verify -> cite -> repair -> conclude
         -> cross-check -> compile -> audit -> ledger

Every stage is recorded in the hash-chained provenance ledger, so the finished
case file can be re-checked offline against the snapshot it was built from.
"""
from __future__ import annotations

import time
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

import duckdb

from pvfic.agents.base import AgentContext, ClaimIds
from pvfic.agents.investigators import default_agents
from pvfic.agents.narrative import NarrativeAgent
from pvfic.agents.planner import Planner
from pvfic.claims.dedupe import dedupe
from pvfic.claims.schemas import Claim, ClaimType, VerificationResult, Verdict
from pvfic.compile.compiler import CaseReport, compile_report
from pvfic.compile.invariant import Violation, audit
from pvfic.evidence.api import EvidenceAPI
from pvfic.ledger.ledger import ProvenanceLedger
from pvfic.verify import citations as citation_gate
from pvfic.verify.contradictions import detect_contradictions
from pvfic.verify.repair import repair_round
from pvfic.verify.verifier import verify_claim, verify_claims_batch


@dataclass
class CaseRun:
    case_id: str
    subject_account_id: str
    claims: list[Claim] = field(default_factory=list)
    results: dict[str, VerificationResult] = field(default_factory=dict)
    checks: dict = field(default_factory=dict)
    contradictions: list = field(default_factory=list)
    report: Optional[CaseReport] = None
    violations: list[Violation] = field(default_factory=list)
    ledger: Optional[ProvenanceLedger] = None
    pre_repair_ids: list[str] = field(default_factory=list)
    injected: dict[str, str] = field(default_factory=dict)
    stats: dict = field(default_factory=dict)

    def publishable_ids(self) -> set[str]:
        return {
            claim.claim_id for claim in self.claims
            if citation_gate.publishable(claim, self.results.get(claim.claim_id),
                                         self.checks.get(claim.claim_id))
        }


def case_window(snapshot_path: Path, case_id: str) -> tuple[datetime | None, datetime | None]:
    conn = duckdb.connect(str(snapshot_path), read_only=True)
    try:
        row = conn.execute(
            "SELECT MIN(timestamp), MAX(timestamp) FROM transactions WHERE case_id = ?",
            [case_id],
        ).fetchone()
    finally:
        conn.close()
    if not row or row[0] is None:
        return None, None
    return row[0], row[1]


def list_cases(snapshot_path: Path, split: str | None = None,
               limit: int | None = None) -> list[dict]:
    conn = duckdb.connect(str(snapshot_path), read_only=True)
    try:
        sql = "SELECT case_id, split, subject_account_id FROM cases"
        binds: list[Any] = []
        if split:
            sql += " WHERE split = ?"
            binds.append(split)
        sql += " ORDER BY case_id"
        rows = conn.execute(sql, binds).fetchall()
    finally:
        conn.close()
    cases = [{"case_id": r[0], "split": r[1], "subject_account_id": r[2]} for r in rows]
    return cases[:limit] if limit else cases


def run_case(
    snapshot_path: Path | str,
    case_id: str,
    backend,
    *,
    budget: float = 7.0,
    repair_rounds: int = 1,
    ledger_path: Path | str | None = None,
    evidence_log_path: Path | str | None = None,
) -> CaseRun:
    snapshot_path = Path(snapshot_path)
    started = time.time()

    evidence = EvidenceAPI(snapshot_path, case_id,
                           log_path=Path(evidence_log_path) if evidence_log_path else None)
    case = evidence.case()
    if case is None:
        raise SystemExit(f"no such case {case_id!r} in {snapshot_path}")
    subject = case["subject_account_id"]
    window_start, window_end = case_window(snapshot_path, case_id)

    ledger = ProvenanceLedger()
    ledger.append(actor="system", operation="case_opened", case_id=case_id,
                  extra_data={"subject_account_id": subject,
                              "backend": getattr(backend, "name", "?")})

    contradictions = detect_contradictions(snapshot_path, case_id)
    if contradictions:
        ledger.append(actor="contradiction_engine", operation="detect_contradictions",
                      case_id=case_id,
                      extra_data={"count": len(contradictions),
                                  "ids": [c.contradiction_id for c in contradictions][:20]})

    ctx = AgentContext(case_id=case_id, subject_account_id=subject, evidence=evidence,
                       window_start=window_start, window_end=window_end)
    nid = ClaimIds(case_id)
    planner = Planner(budget=budget)
    agents = default_agents()
    runs = planner.run(ctx, agents, backend, nid)

    claims: list[Claim] = []
    for run in runs:
        claims.extend(run.claims)
        ledger.append(actor=run.agent, operation="claims_emitted", case_id=case_id,
                      extra_data={"count": len(run.claims),
                                  "claim_ids": [c.claim_id for c in run.claims],
                                  "evidence_calls": run.evidence_calls})

    claims, alias = dedupe(claims)
    if alias:
        ledger.append(actor="system", operation="claims_deduplicated", case_id=case_id,
                      extra_data={"aliases": alias})

    results_list = verify_claims_batch(claims, snapshot_path, contradictions)
    results = {r.claim_id: r for r in results_list}
    for result in results_list:
        ledger.append_verification_result(result)

    checks = citation_gate.check_all(claims, results)
    ledger.append(actor="citation_gate", operation="check_citations", case_id=case_id,
                  extra_data={"failed": [cid for cid, c in checks.items() if not c.ok]})

    pre_repair_ids = [claim.claim_id for claim in claims]
    repair_info = {"attempted": 0, "recovered": 0, "agents": []}
    for _ in range(repair_rounds):
        outcome = repair_round(ctx, agents, backend, nid, claims, results, checks,
                               snapshot_path, contradictions)
        if not outcome.claims:
            break
        claims.extend(outcome.claims)
        repair_info = outcome.to_dict()
        ledger.append(actor="repair", operation="repair_round", case_id=case_id,
                      extra_data=repair_info)
        for claim in outcome.claims:
            if claim.claim_id in results:
                ledger.append_verification_result(results[claim.claim_id])

    narrator = NarrativeAgent()
    conclusions = narrator.conclude(ctx, claims, _publishable(claims, results, checks), nid,
                                    disputed=bool(contradictions))
    for claim in conclusions:
        claims.append(claim)
        result = verify_claim(claim, snapshot_path, contradictions, results)
        results[claim.claim_id] = result
        checks.update(citation_gate.check_all([claim], results))
        ledger.append(actor=narrator.name, operation="claims_emitted", case_id=case_id,
                      extra_data={"claim_ids": [claim.claim_id]})
        ledger.append_verification_result(result)

    report = compile_report(case_id, subject, claims, results, checks, contradictions,
                            ledger_head=ledger.head_hash)
    ledger.append(actor="compiler", operation="compile_report", case_id=case_id,
                  extra_data={"findings": len(report.findings),
                              "assessment": len(report.assessment),
                              "withheld": len(report.withheld)})
    violations = audit(report, claims, results, checks, contradictions)
    ledger.append(actor="auditor", operation="invariant_audit", case_id=case_id,
                  extra_data={"violations": [v.to_dict() for v in violations]})
    report.ledger_head = ledger.head_hash

    if ledger_path:
        ledger.save(Path(ledger_path))
    evidence.close()

    injected = dict(getattr(backend, "injected", {}))
    published = _publishable(claims, results, checks)
    run_record = CaseRun(
        case_id=case_id, subject_account_id=subject, claims=claims, results=results,
        checks=checks, contradictions=list(contradictions), report=report,
        violations=violations, ledger=ledger, pre_repair_ids=pre_repair_ids,
        injected=injected,
    )
    run_record.stats = {
        "claims": len(claims),
        "deduplicated": len(alias),
        "verdicts": dict(Counter(r.verdict.value for r in results.values())),
        "citation_failures": sum(1 for c in checks.values() if not c.ok),
        "findings": len(report.findings),
        "assessment": len(report.assessment),
        "withheld": len(report.withheld),
        "contradictions": len(contradictions),
        "violations": len(violations),
        "faults_injected": len(injected),
        "faults_blocked": sum(1 for cid in injected if cid not in published),
        "repair": repair_info,
        "evidence_calls": len(evidence.calls),
        "agents_run": [run.agent for run in runs],
        "planner_log": planner.log,
        "ledger_entries": ledger.length,
        "backend": getattr(backend, "name", "?"),
        "seconds": round(time.time() - started, 3),
    }
    return run_record


def _publishable(claims: list[Claim], results: dict, checks: dict) -> set[str]:
    return {
        claim.claim_id for claim in claims
        if citation_gate.publishable(claim, results.get(claim.claim_id),
                                     checks.get(claim.claim_id))
    }
