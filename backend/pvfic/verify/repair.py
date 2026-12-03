"""Verifier-guided repair.

A rejected claim is not simply dropped. The agent that produced it is re-run
with the verifier's complaint attached to its evidence context, and whatever
it emits is verified from scratch. Nothing is accepted for being a retry: a
repaired claim faces the identical verifier and the identical citation gate,
and an agent that is careless twice is rejected twice.

This is what keeps strict verification from costing findings. The verifier has
just recomputed the true value, so the feedback it can give is specific rather
than "try again".
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from pvfic.agents.base import Agent, AgentContext, ClaimIds
from pvfic.claims.schemas import Claim, VerificationResult, Verdict
from pvfic.claims.dedupe import dedupe, signature
from pvfic.verify import citations as citation_gate
from pvfic.verify.verifier import verify_claims_batch


@dataclass
class RepairOutcome:
    attempted: int = 0
    recovered: int = 0
    agents: list[str] = field(default_factory=list)
    claims: list[Claim] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {"attempted": self.attempted, "recovered": self.recovered,
                "agents": self.agents}


def repairable(result: VerificationResult | None, check) -> bool:
    """Whether a second attempt by the same agent could plausibly succeed.

    A REFUTED or UNSUPPORTED claim is the agent's own error, and a failed
    citation is too. A DISPUTED verdict is not: it means the underlying
    records are in conflict, which no amount of re-drafting fixes, so those
    claims are left alone and the contradiction is disclosed instead.
    """
    if result is None:
        return True
    if result.verdict == Verdict.DISPUTED:
        return False
    if result.verdict in (Verdict.REFUTED, Verdict.UNSUPPORTED):
        return not result.contradiction_ids
    return bool(check is not None and not check.ok)


def repair_round(
    ctx: AgentContext,
    agents: list[Agent],
    backend,
    nid: ClaimIds,
    claims: list[Claim],
    results: dict[str, VerificationResult],
    checks: dict,
    snapshot_path: Path,
    contradictions: list | None = None,
) -> RepairOutcome:
    """One bounded second attempt, using the verdicts as feedback."""
    failing_agents = {
        claim.source_agent for claim in claims
        if not citation_gate.publishable(claim, results.get(claim.claim_id),
                                         checks.get(claim.claim_id))
        and repairable(results.get(claim.claim_id), checks.get(claim.claim_id))
    }
    outcome = RepairOutcome(agents=sorted(failing_agents))
    if not failing_agents:
        return outcome

    # Signatures already present, mapped to the claim ID that owns them: a
    # redraft that repeats an existing claim is dropped, and anything that
    # referenced the dropped copy is pointed at the original.
    seen: dict[str, str] = {signature(claim): claim.claim_id for claim in claims}
    complaints = [
        {"claim_id": cid, "verdict": result.verdict.value,
         "verifier_explanation": result.explanation,
         "observed_result": result.observed_result}
        for cid, result in results.items() if result.verdict != Verdict.VERIFIED
    ]
    complaints += [
        {"claim_id": cid, "verdict": "UNCITED", "verifier_explanation": check.reason}
        for cid, check in checks.items() if not check.ok
    ]

    fresh: list[Claim] = []
    for agent in agents:
        if agent.name not in failing_agents:
            continue
        probe = agent.probe(ctx)
        drafts = agent.draft(ctx, probe, nid)
        context = {k: v for k, v in probe.items() if not k.startswith("_")}
        context["verifier_feedback"] = complaints
        fresh.extend(backend.emit_claims(agent.name, drafts, context))

    fresh, _alias = dedupe(fresh, known=seen)
    if not fresh:
        return outcome
    outcome.attempted = len(fresh)
    new_results = verify_claims_batch(fresh, snapshot_path, contradictions)
    for result in new_results:
        results[result.claim_id] = result
    new_checks = citation_gate.check_all(fresh, results)
    checks.update(new_checks)
    outcome.recovered = sum(
        1 for claim in fresh
        if citation_gate.publishable(claim, results.get(claim.claim_id),
                                     checks.get(claim.claim_id))
    )
    outcome.claims = fresh
    return outcome
