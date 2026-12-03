import json
from pathlib import Path

import pytest
import duckdb

from pvfic.claims.schemas import Claim
from pvfic.verify.verifier import verify_claims_batch
from pvfic.verify.contradictions import detect_contradictions
from pvfic.ledger.ledger import ProvenanceLedger, build_case_ledger, validate_chain

# Paths are derived from this file so the suite runs on any machine and in CI,
# rather than from one developer's drive letter.
REPO_ROOT = Path(__file__).resolve().parents[3]
DATA_DIR = REPO_ROOT / "data"
CASES_DIR = DATA_DIR / "cases"
SNAPSHOT = DATA_DIR / "snapshots" / "pvfic_snapshot.duckdb"

def claims_for_case(case_id: str, snapshot_path: Path) -> list[Claim]:
    """Build the case's claims the way the pipeline does.

    A case bundle holds records and gold labels, not claims: claims are
    produced at investigation time by the Phase 5 agents. This helper runs
    those agents against the snapshot so the verification and ledger checks
    below exercise real claims rather than fixtures.
    """
    from pvfic.agents.backends import MockBackend
    from pvfic.agents.base import AgentContext, ClaimIds
    from pvfic.agents.investigators import default_agents
    from pvfic.evidence.api import EvidenceAPI
    from pvfic.pipeline import case_window

    evidence = EvidenceAPI(snapshot_path, case_id)
    case = evidence.case()
    window_start, window_end = case_window(snapshot_path, case_id)
    ctx = AgentContext(case_id=case_id, subject_account_id=case["subject_account_id"],
                       evidence=evidence, window_start=window_start, window_end=window_end)
    nid = ClaimIds(case_id)
    claims: list[Claim] = []
    for agent in default_agents():
        claims.extend(agent.run(ctx, MockBackend(), nid).claims)
    evidence.close()
    return claims


# Helper to load a case bundle and its claims
def load_case_and_claims(case_filename: str, snapshot_path: Path):
    case_path = CASES_DIR / case_filename
    data = json.loads(case_path.read_text(encoding="utf-8"))
    claims = [Claim.model_validate(c) for c in data.get("claims", [])]
    if not claims:
        claims = claims_for_case(data["case_id"], snapshot_path)
    return data, claims

@pytest.fixture(scope="module")
def snapshot_path():
    if not SNAPSHOT.exists():
        pytest.skip("run `python scripts/generate_dataset.py` first")
    return SNAPSHOT

def test_verification_and_ledger(snapshot_path: Path, tmp_path: Path):
    # Load a sample case with claims – pick the first case file alphabetically
    case_files = sorted(CASES_DIR.glob("case_*.json"))
    assert case_files, "No case JSON files found"
    case_data, claims = load_case_and_claims(case_files[0].name, snapshot_path)
    assert claims, "No claims were produced for this case"

    # Detect contradictions for the case
    contradictions = detect_contradictions(snapshot_path, case_data["case_id"])
    # Run verification batch
    results = verify_claims_batch(claims, snapshot_path, contradictions)
    assert len(results) == len(claims)

    # Build a ledger for this case and write to a temporary file
    ledger = build_case_ledger(case_data["case_id"], results)
    ledger_path = tmp_path / "ledger.jsonl"
    ledger.save(ledger_path)

    # Validate the written ledger – should be valid
    validation = validate_chain(ledger_path)
    assert validation.valid, validation.message

    # Tamper with the ledger: modify the previous_hash of the second entry
    # Load raw lines
    lines = ledger_path.read_text(encoding="utf-8").splitlines()
    if len(lines) > 2:
        entry2 = json.loads(lines[2])
        entry2["previous_hash"] = "0" * 64  # corrupt link
        lines[2] = json.dumps(entry2)
        corrupted_path = tmp_path / "corrupted_ledger.jsonl"
        corrupted_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        corrupted_validation = validate_chain(corrupted_path)
        assert not corrupted_validation.valid
        assert "previous_hash mismatch" in corrupted_validation.message

def test_verifier_has_no_llm_imports():
    verifier_src = (REPO_ROOT / "backend/pvfic/verify/verifier.py").read_text(encoding="utf-8")
    # "llm" is excluded from the substring scan because it appears inside the
    # prose of the module docstring ("the LLM never verifies its own claims").
    # Import statements are what this test is for, so they are checked directly.
    forbidden_keywords = ["openai", "anthropic", "cohere", "langchain", "gpt"]
    for kw in forbidden_keywords:
        assert kw not in verifier_src.lower(), f"Forbidden import '{kw}' found in verifier"
    import_lines = [
        line for line in verifier_src.splitlines()
        if line.startswith("import ") or line.startswith("from ")
    ]
    assert not [line for line in import_lines if "llm" in line.lower()], (
        "verifier.py must not import any model client"
    )
