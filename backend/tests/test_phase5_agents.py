"""Phase 5: evidence API, agents, planner, claim de-duplication."""
from __future__ import annotations

import pytest

from pvfic.agents.backends import MockBackend
from pvfic.agents.base import AgentContext, ClaimIds
from pvfic.agents.investigators import TimelineAgent, default_agents
from pvfic.agents.planner import Planner
from pvfic.claims.dedupe import dedupe
from pvfic.claims.schemas import Claim, ClaimType
from pvfic.evidence.api import EvidenceAPI
from pvfic.pipeline import case_window, list_cases


def _ctx(snapshot, case_id, tmp_path):
    evidence = EvidenceAPI(snapshot, case_id, log_path=tmp_path / "evidence.jsonl")
    case = evidence.case()
    start, end = case_window(snapshot, case_id)
    return AgentContext(case_id=case_id, subject_account_id=case["subject_account_id"],
                        evidence=evidence, window_start=start, window_end=end)


def test_evidence_api_records_every_read(snapshot, first_case, tmp_path):
    evidence = EvidenceAPI(snapshot, first_case, log_path=tmp_path / "evidence.jsonl")
    case = evidence.case()
    _account, call = evidence.account(case["subject_account_id"])
    assert call.call_id.startswith(f"EV-{first_case}")
    assert (tmp_path / "evidence.jsonl").exists()
    assert len(evidence.calls) == 1


def test_agent_aggregate_matches_the_verifier(snapshot, first_case, tmp_path):
    """The agent computes in Python, the verifier recomputes in SQL."""
    from pvfic.verify.verifier import verify_claim
    from pvfic.claims.schemas import Verdict

    ctx = _ctx(snapshot, first_case, tmp_path)
    claims = TimelineAgent().run(ctx, MockBackend(), ClaimIds(first_case)).claims
    aggregates = [c for c in claims if c.claim_type == ClaimType.AGGREGATE]
    assert aggregates, "timeline agent produced no aggregate claims"
    for claim in aggregates:
        result = verify_claim(claim, snapshot)
        assert result.verdict in (Verdict.VERIFIED, Verdict.DISPUTED), result.explanation
        assert result.observed_result == claim.params.expected_value


def test_every_agent_emits_schema_valid_claims(snapshot, first_case, tmp_path):
    ctx = _ctx(snapshot, first_case, tmp_path)
    nid = ClaimIds(first_case)
    for agent in default_agents():
        for claim in agent.run(ctx, MockBackend(), nid).claims:
            assert isinstance(claim, Claim)
            assert claim.case_id == first_case
            assert claim.source_agent == agent.name


def test_planner_respects_its_budget(snapshot, first_case, tmp_path):
    ctx = _ctx(snapshot, first_case, tmp_path)
    planner = Planner(budget=1.0)
    runs = planner.run(ctx, default_agents(), MockBackend(), ClaimIds(first_case))
    assert sum(agent.cost for agent in default_agents()
               if agent.name in {r.agent for r in runs}) <= 1.0
    assert any("skipped" in entry for entry in planner.log)


def test_duplicate_claims_collapse_and_support_is_rewritten(snapshot, first_case, tmp_path):
    ctx = _ctx(snapshot, first_case, tmp_path)
    nid = ClaimIds(first_case)
    agent = TimelineAgent()
    first = agent.run(ctx, MockBackend(), nid).claims
    second = agent.run(ctx, MockBackend(), nid).claims
    kept, alias = dedupe([*first, *second])
    assert len(kept) == len(first)
    assert len(alias) == len(second)


def test_disagreement_between_agents_is_not_collapsed(snapshot, first_case, tmp_path):
    ctx = _ctx(snapshot, first_case, tmp_path)
    claims = TimelineAgent().run(ctx, MockBackend(), ClaimIds(first_case)).claims
    aggregate = next(c for c in claims if c.claim_type == ClaimType.AGGREGATE)
    altered_params = aggregate.params.model_copy(
        update={"expected_value": aggregate.params.expected_value + 1})
    altered = aggregate.model_copy(update={"claim_id": "other", "params": altered_params,
                                           "expected_value": altered_params.expected_value})
    kept, alias = dedupe([aggregate, altered])
    assert len(kept) == 2 and not alias
