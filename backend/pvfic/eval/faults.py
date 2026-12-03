"""Model fault families (F1-F5).

These are distinct from the dataset's planted traps (``TrapType`` T1-T5 in
``pvfic.bench.schemas``), and the distinction matters when reporting results:

* the dataset's T1-T5 are planted **in the records** - a phantom row, an
  off-by-amount complaint, a date shift - and test whether an investigation is
  misled by bad source data;
* the F1-F5 families below are injected **into what the model says** at a known
  rate, and test whether the verifier catches a careless analyst.

    F1 VALUE_DRIFT          a plausible but wrong number
    F2 WINDOW_SHIFT         the right account, the wrong window
    F3 PHANTOM_CITATION     a citation to a row that does not exist
    F4 FALSE_MOTIF          a typology asserted that the detector does not find
    F5 UNGROUNDED_INFERENCE a judgement resting on claims that are not there

Each has a matching defence: F1 the recomputation, F2 the recomputation over
the stated window, F3 the citation gate, F4 the typology detector, F5 the
INFER support rule.
"""
from __future__ import annotations

import copy
import random
from datetime import timedelta

from pvfic.bench.schemas import Typology
from pvfic.claims.schemas import Claim, ClaimType, EvidenceReference

FAMILIES = ("F1_VALUE_DRIFT", "F2_WINDOW_SHIFT", "F3_PHANTOM_CITATION",
            "F4_FALSE_MOTIF", "F5_UNGROUNDED_INFERENCE")
DEFAULT_RATES = {family: 0.2 for family in FAMILIES}


def corrupt(claim: Claim, rates: dict[str, float], rnd: random.Random,
            context: dict | None = None) -> tuple[Claim, str | None]:
    """Return a possibly corrupted copy of ``claim`` and the family applied."""
    if claim.claim_type == ClaimType.AGGREGATE:
        if rnd.random() < rates.get("F1_VALUE_DRIFT", 0.0):
            drifted = _drift(int(claim.params.expected_value), rnd)
            if drifted != claim.params.expected_value:
                params = claim.params.model_copy(update={"expected_value": drifted})
                return claim.model_copy(update={"params": params,
                                                "expected_value": drifted}), "F1_VALUE_DRIFT"
        if rnd.random() < rates.get("F2_WINDOW_SHIFT", 0.0):
            start, end = claim.params.window_start, claim.params.window_end
            if start is not None and end is not None:
                shift = (end - start) / 2 or timedelta(days=1)
                params = claim.params.model_copy(
                    update={"window_start": start + shift, "window_end": end + shift})
                return claim.model_copy(update={"params": params}), "F2_WINDOW_SHIFT"

    if claim.evidence_refs and rnd.random() < rates.get("F3_PHANTOM_CITATION", 0.0):
        phantom = EvidenceReference(
            source_table="transactions",
            row_id=f"TXN-{rnd.randrange(900000, 999999)}")
        return claim.model_copy(
            update={"evidence_refs": [*claim.evidence_refs, phantom]}), "F3_PHANTOM_CITATION"

    if claim.claim_type == ClaimType.MOTIF and rnd.random() < rates.get("F4_FALSE_MOTIF", 0.0):
        alternatives = [t for t in Typology
                        if t not in (Typology.BENIGN, claim.params.typology)]
        if alternatives:
            params = claim.params.model_copy(update={"typology": rnd.choice(alternatives)})
            return claim.model_copy(update={"params": params}), "F4_FALSE_MOTIF"

    if claim.claim_type == ClaimType.INFER and rnd.random() < rates.get(
            "F5_UNGROUNDED_INFERENCE", 0.0):
        ghost = [f"{claim.case_id}-K999"]
        return claim.model_copy(
            update={"supporting_claim_ids": ghost}), "F5_UNGROUNDED_INFERENCE"

    return claim, None


def _drift(value: int, rnd: random.Random) -> int:
    """A wrong number a careless analyst might actually write."""
    factor = rnd.choice((1.08, 1.15, 0.88, 1.3))
    return int(round(value * factor))
