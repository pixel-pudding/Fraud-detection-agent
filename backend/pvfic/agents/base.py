"""Agent framework (Stage B).

An agent reads the case through the Evidence API, drafts typed claims from
what it read, and hands them to a model backend. No agent writes report prose,
and no agent can mark its own work verified: everything it emits goes to the
deterministic verifier and the citation gate.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Optional

from pvfic.claims.schemas import Claim, ClaimType, EvidenceReference
from pvfic.evidence.api import EvidenceAPI, EvidenceCall


@dataclass
class AgentContext:
    """Everything an agent is allowed to know about the case."""

    case_id: str
    subject_account_id: str
    evidence: EvidenceAPI
    window_start: Optional[datetime] = None
    window_end: Optional[datetime] = None
    notes: dict[str, Any] = field(default_factory=dict)


class ClaimIds:
    """Sequential claim IDs scoped to one case."""

    def __init__(self, case_id: str, prefix: str = "K") -> None:
        self.case_id = case_id
        self.prefix = prefix
        self.n = 0

    def __call__(self) -> str:
        self.n += 1
        return f"{self.case_id}-{self.prefix}{self.n:03d}"


@dataclass
class AgentRun:
    agent: str
    claims: list[Claim] = field(default_factory=list)
    evidence_calls: int = 0
    context: dict = field(default_factory=dict)


def build_claim(
    nid: ClaimIds,
    ctx: AgentContext,
    claim_type: ClaimType,
    subject: str,
    predicate: str,
    expected_value: Any,
    params: dict,
    agent: str,
    calls: list[EvidenceCall] | None = None,
    refs: list[EvidenceReference] | None = None,
    supporting_claim_ids: list[str] | None = None,
) -> Claim:
    """Assemble a frozen Claim with its citations attached."""
    calls = calls or []
    if refs is None:
        refs = []
        for call in calls:
            refs.extend(call.refs())
    seen: set[tuple[str, str]] = set()
    unique: list[EvidenceReference] = []
    for ref in refs:
        key = (ref.source_table, ref.row_id)
        if key not in seen:
            seen.add(key)
            unique.append(ref)
    return Claim(
        claim_id=nid(),
        case_id=ctx.case_id,
        claim_type=claim_type,
        subject=subject,
        predicate=predicate,
        expected_value=expected_value,
        source_agent=agent,
        supporting_claim_ids=supporting_claim_ids or [],
        evidence_refs=unique,
        evidence_call_ids=[c.call_id for c in calls],
        params=params,
    )


class Agent:
    """Base class. ``cost`` and ``expected_yield`` are read by the planner."""

    name: str = "agent"
    cost: float = 1.0
    expected_yield: float = 1.0

    def probe(self, ctx: AgentContext) -> dict:
        raise NotImplementedError

    def draft(self, ctx: AgentContext, probe: dict, nid: ClaimIds) -> list[Claim]:
        raise NotImplementedError

    def run(self, ctx: AgentContext, backend, nid: ClaimIds) -> AgentRun:
        before = len(ctx.evidence.calls)
        probe = self.probe(ctx)
        drafts = self.draft(ctx, probe, nid)
        context = {k: v for k, v in probe.items() if not k.startswith("_")}
        context["case_id"] = ctx.case_id
        context["subject_account_id"] = ctx.subject_account_id
        claims = backend.emit_claims(self.name, drafts, context)
        return AgentRun(self.name, claims, len(ctx.evidence.calls) - before, context)
