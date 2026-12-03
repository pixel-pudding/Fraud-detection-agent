"""Verification-gated report compiler (Stage D).

The compiler is handed verdicts, not sentences. For every claim that passed
both the verifier and the citation gate it renders a line from the claim's
parameters and the verifier's *observed* value - never from the value the
agent asserted and never from model prose. Each number it emits is registered
as it is emitted, which is what makes the invariant audit in
``pvfic.compile.invariant`` possible.

Claims that did not survive are not silently dropped: they are listed, with
the verifier's reason, in a withheld-evidence section of the same file.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from pvfic.claims.schemas import (
    Claim,
    ClaimType,
    ContradictionRecord,
    VerificationResult,
    Verdict,
)

METRIC_WORDS = {
    "sum_amount_cents": "Total {direction} value",
    "count_txns": "Number of {direction} transfers",
    "distinct_counterparties": "Distinct {direction} counterparties",
    "avg_amount_cents": "Average {direction} transfer",
    "max_amount_cents": "Largest single {direction} transfer",
}
DIRECTION_WORDS = {"incoming": "inbound", "outgoing": "outbound", "both": "total"}
TYPOLOGY_WORDS = {
    "fan_in": "aggregation of inbound credits from many sources",
    "fan_out": "rapid dispersal to many counterparties",
    "smurfing": "structuring of transfers below the reporting threshold",
    "rapid_movement": "funds passed straight through the account",
    "shared_device": "several accounts operated from one device",
}
MONEY_METRICS = ("sum_amount_cents", "avg_amount_cents", "max_amount_cents")
RECORD_WORDS = {"transactions": "Transaction", "accounts": "Account",
                "devices": "Device", "sessions": "Session", "kyc": "KYC record",
                "complaints": "Complaint"}


@dataclass
class ReportLine:
    text: str
    claim_id: str
    claim_type: str
    evidence_row_ids: list[str] = field(default_factory=list)


@dataclass
class CaseReport:
    case_id: str
    subject_account_id: str
    findings: list[ReportLine] = field(default_factory=list)
    assessment: list[ReportLine] = field(default_factory=list)
    withheld: list[dict] = field(default_factory=list)
    contradictions: list[dict] = field(default_factory=list)
    registered_tokens: set[str] = field(default_factory=set)
    ledger_head: str = ""

    def body(self) -> str:
        return "\n".join(line.text for line in self.findings + self.assessment)

    def as_text(self) -> str:
        out = [f"CASE FILE {self.case_id}    subject account {self.subject_account_id}", ""]
        out.append("FINDINGS (every statement below was recomputed from the snapshot)")
        out += [f"  {i + 1}. {line.text}" for i, line in enumerate(self.findings)] or ["  (none)"]
        out += ["", "ASSESSMENT (inference, not fact)"]
        out += [f"  - {line.text}" for line in self.assessment] or ["  (none)"]
        if self.contradictions:
            out += ["", "DISCLOSED CONTRADICTIONS"]
            out += [f"  ! {c.get('contradiction_type', 'contradiction')}: "
                    f"{c.get('description', '')}" for c in self.contradictions]
        if self.withheld:
            out += ["", f"EVIDENCE WITHHELD ({len(self.withheld)} claim(s) did not survive "
                        f"verification and are excluded from the findings above)"]
            for item in self.withheld:
                out.append(f"  x {item['claim_id']} [{item['status']}] {item['claim_type']} "
                           f"by {item['source_agent']}: {item['reason']}")
        out += ["", f"ledger head  {self.ledger_head}"]
        return "\n".join(out)

    def to_dict(self) -> dict:
        return {
            "case_id": self.case_id,
            "subject_account_id": self.subject_account_id,
            "findings": [line.__dict__ for line in self.findings],
            "assessment": [line.__dict__ for line in self.assessment],
            "withheld": self.withheld,
            "contradictions": self.contradictions,
            "ledger_head": self.ledger_head,
        }


class Compiler:
    def __init__(self, report: CaseReport) -> None:
        self.report = report

    # -- token registration -------------------------------------------------

    def _register(self, *values: Any) -> None:
        for value in values:
            self.report.registered_tokens.add(str(value))

    def _money(self, cents: int) -> str:
        text = f"USD {cents / 100:,.2f}"
        self._register(f"{cents / 100:,.2f}", cents, cents / 100)
        return text

    def _cite(self, row_ids: list[str], cap: int = 6) -> str:
        shown = row_ids[:cap]
        self._register(*shown, len(row_ids))
        extra = ""
        if len(row_ids) > len(shown):
            extra = f" +{len(row_ids) - len(shown)} more"
            self._register(len(row_ids) - len(shown))
        return f"[{', '.join(shown)}{extra}]"

    # -- renderers ----------------------------------------------------------

    def render(self, claim: Claim, result: VerificationResult) -> ReportLine | None:
        renderer = {
            ClaimType.LOOKUP: self._lookup,
            ClaimType.AGGREGATE: self._aggregate,
            ClaimType.MOTIF: self._motif,
            ClaimType.TEMPORAL: self._temporal,
            ClaimType.LINK: self._link,
            ClaimType.INFER: self._infer,
        }.get(claim.claim_type)
        if renderer is None:
            return None
        return ReportLine(renderer(claim, result), claim.claim_id,
                          claim.claim_type.value, list(result.evidence_row_ids))

    def _lookup(self, claim: Claim, result: VerificationResult) -> str:
        params = claim.params
        self._register(result.observed_result, params.record_id)
        subject = ("The subject account" if params.table == "accounts"
                   else f"{RECORD_WORDS[params.table]} {params.record_id}")
        return (f"{subject} is recorded with {params.field.replace('_', ' ')} "
                f"“{result.observed_result}”. {self._cite([params.record_id])}")

    def _aggregate(self, claim: Claim, result: VerificationResult) -> str:
        params = claim.params
        direction = DIRECTION_WORDS[params.direction]
        label = METRIC_WORDS[params.metric].format(direction=direction)
        observed = int(result.observed_result)
        rows = list(result.evidence_row_ids)
        window = ""
        if params.window_start and params.window_end:
            start = params.window_start.date().isoformat()
            end = params.window_end.date().isoformat()
            # Only the whole dates are registered, not their digit groups: the
            # sentence prints them whole, and registering "2024" or "12"
            # separately would let a fabricated figure be stripped piecemeal.
            self._register(start, end)
            window = f" between {start} and {end}"
        self._register(observed, len(rows))
        if params.metric in MONEY_METRICS:
            return (f"{label}{window}: {self._money(observed)}, across "
                    f"{len(rows)} transfers examined. {self._cite(rows)}")
        return f"{label}{window}: {observed}. {self._cite(rows)}"

    def _motif(self, claim: Claim, result: VerificationResult) -> str:
        typology = claim.params.typology.value
        observed = result.observed_result or {}
        reason = str(observed.get("reason", "")) if isinstance(observed, dict) else ""
        self._register(*re.findall(r"[\d,]+\.?\d*", reason))
        rows = list(claim.params.candidate_txn_ids)
        return (f"A {typology.replace('_', ' ')} pattern is confirmed by the detector "
                f"— {TYPOLOGY_WORDS.get(typology, typology)}: {reason} "
                f"{self._cite(rows)}")

    def _temporal(self, claim: Claim, result: VerificationResult) -> str:
        params = claim.params
        # Register the number exactly as the sentence prints it. `max_hours` is
        # a float (4.0) rendered with :g as "4", and registering only the float
        # left a bare "4" standing in the text for the auditor to find.
        self._register(f"{params.max_hours:g}", params.max_hours,
                       params.primary_txn_id, params.secondary_txn_id)
        observed = result.observed_result or {}
        if isinstance(observed, dict) and "diff_hours" in observed:
            self._register(observed["diff_hours"], round(float(observed["diff_hours"]), 2))
        if params.relation == "within_window_hours":
            return (f"Funds left the account within {params.max_hours:g} hours of arriving, "
                    f"the pattern characteristic of pass-through activity. "
                    f"{self._cite([params.primary_txn_id, params.secondary_txn_id])}")
        return (f"Temporal relation {params.relation.replace('_', ' ')} holds between the "
                f"cited transfers. "
                f"{self._cite([params.primary_txn_id, params.secondary_txn_id])}")

    def _link(self, claim: Claim, result: VerificationResult) -> str:
        params = claim.params
        observed = result.observed_result or {}
        linked = observed.get("linked_accounts", []) if isinstance(observed, dict) else []
        others = max(len(linked) - 1, 0)
        # Every number the sentence prints is registered, including derived
        # ones: the invariant audit fails on any digit it did not register,
        # and that is how this very line was caught during development.
        self._register(params.device_id, len(linked), others, *linked)
        return (f"The subject account shares device {params.device_id} with "
                f"{others} other account(s) in this case. "
                f"{self._cite([params.device_id] if params.device_id else [])}")

    def _infer(self, claim: Claim, result: VerificationResult) -> str:
        conclusion = str(claim.params.conclusion).rstrip(".")
        support = list(claim.supporting_claim_ids)
        self._register(*re.findall(r"[\d,]+\.?\d*", conclusion), *support, len(support))
        return (f"Analyst assessment (inference, not a verified fact): {conclusion}. "
                f"Rests on {len(support)} verified finding(s): {self._cite(support)}.")


def compile_report(
    case_id: str,
    subject_account_id: str,
    claims: list[Claim],
    results: dict[str, VerificationResult],
    citations: dict,
    contradictions: list[ContradictionRecord] | None = None,
    ledger_head: str = "",
) -> CaseReport:
    """Render a case file from verdicts. Only fully gated claims are published."""
    report = CaseReport(case_id, subject_account_id, ledger_head=ledger_head)
    compiler = Compiler(report)
    for claim in claims:
        result = results.get(claim.claim_id)
        citation = citations.get(claim.claim_id)
        gated = bool(result and result.verdict == Verdict.VERIFIED
                     and citation is not None and citation.ok)
        if not gated:
            reason = ""
            if result is None:
                status = "UNVERIFIED"
                reason = "no verification result"
            elif result.verdict != Verdict.VERIFIED:
                status = result.verdict.value
                reason = result.explanation
            else:
                status = "UNCITED"
                reason = citation.reason if citation else "citation gate failed"
            report.withheld.append({
                "claim_id": claim.claim_id, "claim_type": claim.claim_type.value,
                "status": status, "source_agent": claim.source_agent, "reason": reason,
                "asserted_value": claim.expected_value,
            })
            continue
        line = compiler.render(claim, result)
        if line is None:
            continue
        if claim.claim_type == ClaimType.INFER:
            report.assessment.append(line)
        else:
            report.findings.append(line)
    for record in contradictions or []:
        payload = record.model_dump(mode="json")
        report.contradictions.append(payload)
        report.registered_tokens.update(
            re.findall(r"[\d,]+\.?\d*", str(payload.get("description", ""))))
    return report
