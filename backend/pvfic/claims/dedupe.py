"""Claim de-duplication.

Two agents asking the same question of the same records produce the same
claim. Keeping both doubles the verification cost and prints the finding twice
in the case file. They are collapsed to one claim ID here, keyed on the claim
type *and* the full parameter set *and* the asserted value, so that genuine
disagreement between two agents is preserved for the contradiction engine
rather than quietly merged away.

The alias map is applied to every ``supporting_claim_ids`` list, so an
inference that rested on a dropped duplicate still points at a real claim.
"""
from __future__ import annotations

import json

from pvfic.claims.schemas import Claim


def signature(claim: Claim) -> str:
    return json.dumps(
        {"type": claim.claim_type.value,
         "params": claim.params.model_dump(mode="json"),
         "expected_value": claim.expected_value},
        sort_keys=True, default=str,
    )


def dedupe(claims: list[Claim],
           known: dict[str, str] | None = None) -> tuple[list[Claim], dict[str, str]]:
    """Return (kept claims, alias map from dropped claim ID to kept claim ID)."""
    kept_by_signature: dict[str, str] = dict(known or {})
    alias: dict[str, str] = {}
    kept: list[Claim] = []
    for claim in claims:
        key = signature(claim)
        if key in kept_by_signature:
            alias[claim.claim_id] = kept_by_signature[key]
            continue
        kept_by_signature[key] = claim.claim_id
        kept.append(claim)
    if not alias:
        return kept, alias
    rewritten: list[Claim] = []
    for claim in kept:
        if any(cid in alias for cid in claim.supporting_claim_ids):
            claim = claim.model_copy(update={
                "supporting_claim_ids": [alias.get(cid, cid)
                                         for cid in claim.supporting_claim_ids]})
        rewritten.append(claim)
    return rewritten, alias
