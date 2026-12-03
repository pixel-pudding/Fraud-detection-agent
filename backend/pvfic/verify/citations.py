"""Citation gate.

The verifier answers "is the value right?". It does not answer "does this
claim cite the rows the value actually rests on?", and the two can come apart:
a claim can state the correct total while citing three unrelated transactions,
or while citing only two of the nine rows that make it up. Both read as
well-evidenced to a human and both are wrong.

This module compares the rows a claim cites against the rows the verifier
touched while recomputing it, and is applied as a second gate *after*
verification. It is deliberately separate from ``pvfic.verify.verifier`` so
that the deterministic verifier stays a pure value check.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from pvfic.claims.schemas import Claim, ClaimType, VerificationResult, Verdict

# Claim types whose factual content rests on specific rows and must cite them.
MUST_CITE = (ClaimType.LOOKUP, ClaimType.AGGREGATE, ClaimType.MOTIF,
             ClaimType.TEMPORAL, ClaimType.LINK)
# Claim types where the cited rows must be the complete contributing set,
# not merely a subset: an aggregate is the sum of exactly those rows.
MUST_BE_COMPLETE = (ClaimType.AGGREGATE,)


@dataclass
class CitationCheck:
    claim_id: str
    ok: bool
    precision: float | None = None
    recall: float | None = None
    cited: list[str] = field(default_factory=list)
    true_rows: list[str] = field(default_factory=list)
    reason: str = ""

    def to_dict(self) -> dict:
        return {"claim_id": self.claim_id, "ok": self.ok, "precision": self.precision,
                "recall": self.recall, "cited_count": len(self.cited),
                "true_row_count": len(self.true_rows), "reason": self.reason}


def check_citations(claim: Claim, result: VerificationResult) -> CitationCheck:
    cited = [ref.row_id for ref in claim.evidence_refs]
    true_rows = list(result.evidence_row_ids)

    if claim.claim_type == ClaimType.INFER:
        return CitationCheck(claim.claim_id, True, reason="inference cites claims, not rows")
    if result.verdict != Verdict.VERIFIED:
        return CitationCheck(claim.claim_id, True, reason="not verified; citation gate not applied")
    if claim.claim_type in MUST_CITE and not cited:
        return CitationCheck(claim.claim_id, False, cited=cited, true_rows=true_rows,
                             reason="factual claim cites no records")

    cited_set, true_set = set(cited), set(true_rows)
    precision = len(cited_set & true_set) / len(cited_set) if cited_set else None
    recall = len(cited_set & true_set) / len(true_set) if true_set else None

    extra = sorted(cited_set - true_set)
    if extra:
        return CitationCheck(claim.claim_id, False, precision, recall, cited, true_rows,
                             f"{len(extra)} cited record(s) did not contribute to this "
                             f"claim, e.g. {extra[:3]}")
    if claim.claim_type in MUST_BE_COMPLETE and recall is not None and recall < 1.0:
        return CitationCheck(claim.claim_id, False, precision, recall, cited, true_rows,
                             f"citations cover only {recall:.0%} of the {len(true_set)} "
                             f"contributing records")
    return CitationCheck(claim.claim_id, True, precision, recall, cited, true_rows)


def check_all(claims: list[Claim],
              results: dict[str, VerificationResult]) -> dict[str, CitationCheck]:
    out: dict[str, CitationCheck] = {}
    for claim in claims:
        result = results.get(claim.claim_id)
        if result is None:
            out[claim.claim_id] = CitationCheck(claim.claim_id, False,
                                                reason="no verification result")
            continue
        out[claim.claim_id] = check_citations(claim, result)
    return out


def publishable(claim: Claim, result: VerificationResult | None,
                citation: CitationCheck | None) -> bool:
    """The full gate: verified by the verifier *and* correctly cited."""
    return bool(result and result.verdict == Verdict.VERIFIED
                and citation and citation.ok)
