"""Conclusion agent.

Runs after verification, not before. It can only build on claims that already
passed the verifier and the citation gate, so a conclusion cannot rest on
something the records do not support. If too little was established, it draws
no conclusion at all rather than reaching for one.
"""
from __future__ import annotations

from pvfic.agents.base import AgentContext, ClaimIds, build_claim
from pvfic.bench.schemas import Typology
from pvfic.claims.schemas import Claim, ClaimType, VerificationResult

MIN_SUPPORT = 2


class NarrativeAgent:
    name = "narrative"

    def conclude(self, ctx: AgentContext, claims: list[Claim],
                 publishable_ids: set[str], nid: ClaimIds,
                 disputed: bool = False) -> list[Claim]:
        by_id = {c.claim_id: c for c in claims}
        motifs = [cid for cid in publishable_ids
                  if by_id[cid].claim_type == ClaimType.MOTIF]
        facts = [cid for cid in publishable_ids
                 if by_id[cid].claim_type in (ClaimType.AGGREGATE, ClaimType.TEMPORAL,
                                              ClaimType.LINK)]
        support = (motifs + facts)[:6]
        if len(support) < MIN_SUPPORT:
            return []
        if motifs:
            typologies = [by_id[cid].params.typology for cid in motifs]
            headline = typologies[0]
            patterns = sorted({t.value for t in typologies})
            conclusion = (
                "verified evidence is consistent with "
                + ", ".join(p.replace("_", " ") for p in patterns)
                + "; recommend escalation for suspicious activity reporting"
            )
        else:
            headline = Typology.BENIGN
            conclusion = ("verified movements are unusual for this account profile but no "
                          "formal typology was confirmed; recommend continued monitoring")
        if disputed:
            # A case whose records contradict each other can still be written
            # up, but only if the conclusion itself says the evidence is
            # disputed. Silently concluding over a disclosed contradiction is
            # exactly the failure the contradiction engine exists to prevent.
            conclusion += ("; note that records in this case are in conflict (see "
                           "disclosed contradictions) and the file requires manual review")
        return [build_claim(
            nid, ctx, ClaimType.INFER, ctx.subject_account_id, "case_conclusion", None,
            {"kind": "INFER", "subject_account_id": ctx.subject_account_id,
             "typology": headline, "conclusion": conclusion,
             "required_min_verified_claims": MIN_SUPPORT,
             "require_no_disputes": not disputed},
            self.name, supporting_claim_ids=support)]
