"""The Report Integrity Invariant.

A stated, machine-checked property of a compiled case file:

    I1  every rendered line cites a claim that the verifier marked VERIFIED
        and that passed the citation gate
    I2  every number in the body was emitted by the renderer from a value the
        verifier observed, a record ID, a window bound or a record count
    I3  every inference rests on at least its required number of verified
        claims
    I4  no withheld claim contributes to the findings
    I5  every detected contradiction is disclosed in the file

The audit is deliberately written against the finished text rather than
against the compiler's intentions: it strips the tokens the renderer
registered and fails if any digit is left standing. A fabricated figure
therefore cannot pass, even if a future change to the compiler introduces one.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from pvfic.claims.schemas import Claim, ClaimType, VerificationResult, Verdict
from pvfic.compile.compiler import CaseReport


@dataclass
class Violation:
    rule: str
    detail: str

    def to_dict(self) -> dict:
        return {"rule": self.rule, "detail": self.detail}


def audit(report: CaseReport, claims: list[Claim],
          results: dict[str, VerificationResult], citations: dict,
          contradictions: list | None = None) -> list[Violation]:
    violations: list[Violation] = []
    by_id = {claim.claim_id: claim for claim in claims}

    for line in report.findings + report.assessment:
        result = results.get(line.claim_id)
        citation = citations.get(line.claim_id)
        if result is None or result.verdict != Verdict.VERIFIED:
            violations.append(Violation("I1", f"line cites claim {line.claim_id} with verdict "
                                              f"{getattr(result, 'verdict', None)}"))
        if citation is not None and not citation.ok:
            violations.append(Violation("I1", f"line cites claim {line.claim_id} which failed "
                                              f"the citation gate"))
        claim = by_id.get(line.claim_id)
        if claim is not None and claim.claim_type == ClaimType.INFER:
            required = getattr(claim.params, "required_min_verified_claims", 1)
            verified_support = [
                cid for cid in claim.supporting_claim_ids
                if cid in results and results[cid].verdict == Verdict.VERIFIED
            ]
            if len(verified_support) < required:
                violations.append(Violation(
                    "I3", f"inference {line.claim_id} rests on {len(verified_support)} "
                          f"verified claim(s), below its stated minimum of {required}"))

    text = report.body()
    for token in sorted(report.registered_tokens, key=len, reverse=True):
        if token:
            text = text.replace(str(token), " ")
    for leftover in re.findall(r"[\d][\d,\.]*", text):
        violations.append(Violation(
            "I2", f"number {leftover!r} in the report was not emitted from a verified value"))

    withheld_ids = {item["claim_id"] for item in report.withheld}
    for line in report.findings:
        if line.claim_id in withheld_ids:
            violations.append(Violation("I4", f"withheld claim {line.claim_id} reached the "
                                              f"findings"))

    disclosed = len(report.contradictions)
    detected = len(contradictions or [])
    if detected > disclosed:
        violations.append(Violation(
            "I5", f"{detected - disclosed} detected contradiction(s) are not disclosed"))
    return violations
