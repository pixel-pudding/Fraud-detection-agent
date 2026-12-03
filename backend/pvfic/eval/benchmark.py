"""Research evaluation (Phase 8).

Five arms are scored on the *identical* claim set from the identical agent
run. The only variable is the gate that decides what reaches the case file:

    A0 free_text        no claim structure, no citations, nothing checked
    A1 no_verifier      claims and citations kept, nothing checked
    A2 self_check       a stand-in for a model checking its own work: it sees
                        the claim but cannot recompute it, so it catches only
                        surface problems, and only some of the time
    A3 verifier         deterministic verifier + citation gate
    A4 verifier_repair  the same gate, plus one feedback-guided repair round

Because every arm is scored against the same verification results, the
differences between arms are attributable to the gate alone.
"""
from __future__ import annotations

import json
import random
import statistics
from dataclasses import dataclass, field
from pathlib import Path

import duckdb

from pvfic.agents.backends import MockBackend, build as build_backend
from pvfic.claims.schemas import Claim, ClaimType, Verdict
from pvfic.eval.faults import DEFAULT_RATES, FAMILIES
from pvfic.pipeline import list_cases, run_case
from pvfic.verify import citations as citation_gate

ARMS = ("A0_free_text", "A1_no_verifier", "A2_self_check", "A3_verifier",
        "A4_verifier_repair")


# ------------------------------------------------------------------ gates

def gate_free_text(claims, results, checks, rnd):
    """Everything is published and nothing is cited."""
    return [claim.model_copy(update={"evidence_refs": []}) for claim in claims]


def gate_no_verifier(claims, results, checks, rnd):
    return list(claims)


def gate_self_check(claims, results, checks, rnd, catch_prob: float = 0.5):
    """Surface-level review only.

    It can read the claim but not recompute it, so it catches a missing
    citation or an obviously empty support set, and even then only
    ``catch_prob`` of the time. This is a baseline shape drawn from what the
    literature reports about self-verification, not a measurement of any
    particular model: replace it with a live model call to measure that.
    """
    known_ids = {claim.claim_id for claim in claims}
    kept = []
    for claim in claims:
        dangling_support = [cid for cid in claim.supporting_claim_ids
                            if cid not in known_ids]
        surface_problem = (
            (claim.claim_type in (ClaimType.AGGREGATE, ClaimType.MOTIF)
             and not claim.evidence_refs)
            or (claim.claim_type == ClaimType.INFER and not claim.supporting_claim_ids)
            # An inference pointing at a claim that is not in the file is
            # visible without recomputing anything, so a self-check can
            # plausibly catch it.
            or bool(dangling_support)
        )
        if surface_problem and rnd.random() < catch_prob:
            continue
        kept.append(claim)
    return kept


def gate_verified(claims, results, checks, rnd):
    return [claim for claim in claims
            if citation_gate.publishable(claim, results.get(claim.claim_id),
                                         checks.get(claim.claim_id))]


GATES = {
    "A0_free_text": gate_free_text,
    "A1_no_verifier": gate_no_verifier,
    "A2_self_check": gate_self_check,
    "A3_verifier": gate_verified,
    "A4_verifier_repair": gate_verified,
}


# ----------------------------------------------------------------- scoring

@dataclass
class ArmScore:
    arm: str
    published: int = 0
    unsupported: int = 0
    phantom_citation: int = 0
    cited: int = 0
    precisions: list[float] = field(default_factory=list)
    recalls: list[float] = field(default_factory=list)
    faults_published: int = 0
    faults_total: int = 0
    by_family: dict = field(default_factory=lambda: {f: [0, 0] for f in FAMILIES})
    honest_total: int = 0
    honest_blocked: int = 0
    ungrounded: int = 0

    def row(self) -> dict:
        def pct(numerator, denominator):
            return None if not denominator else round(100.0 * numerator / denominator, 1)

        return {
            "arm": self.arm,
            "statements_published": self.published,
            "unsupported_%": pct(self.unsupported, self.published),
            "phantom_citation_%": pct(self.phantom_citation, self.published),
            "cited_%": pct(self.cited, self.published),
            "citation_precision": (round(statistics.mean(self.precisions), 3)
                                   if self.precisions else None),
            "citation_recall": (round(statistics.mean(self.recalls), 3)
                                if self.recalls else None),
            "faults_blocked_%": pct(self.faults_total - self.faults_published,
                                    self.faults_total),
            "false_rejection_%": pct(self.honest_blocked, self.honest_total),
            "ungrounded_inferences": self.ungrounded,
        }


def score_arm(claims: list[Claim], results: dict, checks: dict, published: list[Claim],
              injected: dict[str, str], acc: ArmScore) -> None:
    published_ids = {claim.claim_id for claim in published}
    for claim in claims:
        family = injected.get(claim.claim_id)
        if family:
            acc.faults_total += 1
            acc.by_family[family][1] += 1
            if claim.claim_id in published_ids:
                acc.faults_published += 1
                acc.by_family[family][0] += 1
        else:
            acc.honest_total += 1
            if claim.claim_id not in published_ids and citation_gate.publishable(
                    claim, results.get(claim.claim_id), checks.get(claim.claim_id)):
                acc.honest_blocked += 1

    for claim in published:
        acc.published += 1
        result = results.get(claim.claim_id)
        check = checks.get(claim.claim_id)
        if not citation_gate.publishable(claim, result, check):
            acc.unsupported += 1
        if check is not None and not check.ok and "did not contribute" in check.reason:
            acc.phantom_citation += 1
        if claim.evidence_refs:
            acc.cited += 1
            if check is not None and check.precision is not None:
                acc.precisions.append(check.precision)
            if check is not None and check.recall is not None:
                acc.recalls.append(check.recall)
        if claim.claim_type == ClaimType.INFER:
            support_ok = [cid for cid in claim.supporting_claim_ids
                          if cid in results and results[cid].verdict == Verdict.VERIFIED]
            if not support_ok:
                acc.ungrounded += 1


def gold_typology(snapshot_path: Path, case_id: str) -> str:
    conn = duckdb.connect(str(snapshot_path), read_only=True)
    try:
        row = conn.execute(
            "SELECT gold_typology, gold_is_fraud FROM case_gold_labels WHERE case_id = ?",
            [case_id],
        ).fetchone()
    finally:
        conn.close()
    return row[0] if row else "benign"


def typology_outcome(published: list[Claim], gold: str) -> tuple[int, int, int]:
    """(true positive, false positive, false negative) for typology confirmation."""
    claimed = {claim.params.typology.value for claim in published
               if claim.claim_type == ClaimType.MOTIF}
    if gold and gold != "benign":
        if gold in claimed:
            return 1, 0, 0
        return 0, 1 if claimed else 0, 1
    return 0, 1 if claimed else 0, 0


# ------------------------------------------------------------------ runner

def run(snapshot_path: Path | str, fault_rate: float = 0.2, limit: int | None = None,
        split: str | None = None, backend_spec: str = "mock", seed: int = 5,
        budget: float = 7.0, out_json: Path | str | None = None) -> dict:
    snapshot_path = Path(snapshot_path)
    cases = list_cases(snapshot_path, split=split, limit=limit)
    scores = {arm: ArmScore(arm) for arm in ARMS}
    detection = {arm: [0, 0, 0] for arm in ARMS}
    rnd = random.Random(seed)
    totals = {"evidence_calls": 0, "ledger_entries": 0, "seconds": 0.0,
              "contradictions": 0, "violations": 0}
    repair_totals = {"attempted": 0, "recovered": 0}
    per_case = []

    for case in cases:
        faults = {family: fault_rate for family in DEFAULT_RATES}
        backend = (MockBackend(seed=rnd.randrange(10 ** 6), faults=faults)
                   if backend_spec == "mock" else build_backend(backend_spec))
        run_record = run_case(snapshot_path, case["case_id"], backend, budget=budget)
        gold = gold_typology(snapshot_path, case["case_id"])

        for key in ("evidence_calls", "ledger_entries", "seconds", "contradictions",
                    "violations"):
            totals[key] += run_record.stats[key]
        repair_totals["attempted"] += run_record.stats["repair"]["attempted"]
        repair_totals["recovered"] += run_record.stats["repair"]["recovered"]

        pre = set(run_record.pre_repair_ids)
        for arm in ARMS:
            universe = (run_record.claims if arm == "A4_verifier_repair"
                        else [c for c in run_record.claims if c.claim_id in pre])
            published = GATES[arm](universe, run_record.results, run_record.checks, rnd)
            score_arm(universe, run_record.results, run_record.checks, published,
                      run_record.injected, scores[arm])
            tp, fp, fn = typology_outcome(published, gold)
            detection[arm][0] += tp
            detection[arm][1] += fp
            detection[arm][2] += fn

        per_case.append({
            "case_id": case["case_id"], "gold_typology": gold,
            **{k: run_record.stats[k] for k in
               ("claims", "findings", "withheld", "violations", "faults_injected",
                "faults_blocked", "contradictions")},
        })

    def prf(counts):
        tp, fp, fn = counts
        precision = tp / (tp + fp) if tp + fp else None
        recall = tp / (tp + fn) if tp + fn else None
        f1 = (2 * precision * recall / (precision + recall)
              if precision and recall else None)
        return {"precision": round(precision, 3) if precision else precision,
                "recall": round(recall, 3) if recall else recall,
                "f1": round(f1, 3) if f1 else f1}

    result = {
        "cases": len(cases),
        "fault_rate": fault_rate,
        "backend": backend_spec,
        "arms": [scores[arm].row() for arm in ARMS],
        "faults_by_family": {
            arm: {family: {"injected": counts[1], "published": counts[0],
                           "blocked_%": None if not counts[1]
                           else round(100 * (counts[1] - counts[0]) / counts[1], 1)}
                  for family, counts in scores[arm].by_family.items()}
            for arm in ARMS},
        "typology_detection": {arm: prf(detection[arm]) for arm in ARMS},
        "repair": {**repair_totals,
                   "recovery_%": None if not repair_totals["attempted"] else
                   round(100 * repair_totals["recovered"] / repair_totals["attempted"], 1)},
        "contradictions_disclosed": totals["contradictions"],
        "invariant_violations": totals["violations"],
        "cost": {"evidence_calls": totals["evidence_calls"],
                 "ledger_entries": totals["ledger_entries"],
                 "seconds": round(totals["seconds"], 2),
                 "seconds_per_case": round(totals["seconds"] / max(len(cases), 1), 3)},
        "per_case": per_case,
    }
    if out_json:
        Path(out_json).parent.mkdir(parents=True, exist_ok=True)
        Path(out_json).write_text(json.dumps(result, indent=2))
    return result


def table(result: dict) -> str:
    columns = ["arm", "statements_published", "unsupported_%", "phantom_citation_%",
               "cited_%", "citation_precision", "citation_recall", "faults_blocked_%",
               "false_rejection_%", "ungrounded_inferences"]
    headers = ["arm", "stmts", "unsup%", "phantom%", "cited%", "cit.P", "cit.R",
               "faults blocked%", "false rej%", "ungrounded"]
    widths = [max(len(h), 15) for h in headers]
    lines = ["  ".join(h.ljust(w) for h, w in zip(headers, widths)),
             "  ".join("-" * w for w in widths)]
    for row in result["arms"]:
        cells = ["-" if row[c] is None else str(row[c]) for c in columns]
        lines.append("  ".join(c.ljust(w) for c, w in zip(cells, widths)))
    return "\n".join(lines)
