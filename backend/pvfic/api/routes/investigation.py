"""Investigation endpoints (Phases 6 and 7).

These are the endpoints the dashboard's four panels read:

    GET /cases                       the case list, with gold labels for the dev split
    POST /cases/{case_id}/investigate run the pipeline and return the case file
    GET /cases/{case_id}/report       the compiled, gated report
    GET /cases/{case_id}/trace        claims, verdicts and citation checks
    GET /cases/{case_id}/evidence     the evidence-call log for the case
    GET /cases/{case_id}/ledger       the provenance chain and its validation

A report is only ever served from a run of the real pipeline, so what the UI
shows is what the verifier passed, never a cached narrative.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Optional

import duckdb
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from pvfic.agents.backends import MockBackend, build as build_backend
from pvfic.config import get_settings
from pvfic.eval.faults import DEFAULT_RATES
from pvfic.ledger.ledger import ProvenanceLedger, validate_chain
from pvfic.pipeline import list_cases, run_case

router = APIRouter(tags=["investigation"])


def _snapshot() -> Path:
    settings = get_settings()
    path = settings.resolved_data_dir / "snapshots" / "pvfic_snapshot.duckdb"
    if not path.exists():
        raise HTTPException(status_code=503,
                            detail="snapshot missing; run `python -m pvfic gen`")
    return path


def _ledger_dir() -> Path:
    path = get_settings().resolved_data_dir / "ledgers"
    path.mkdir(parents=True, exist_ok=True)
    return path


class InvestigateRequest(BaseModel):
    backend: str = Field(default="mock", description="mock | anthropic | openai | gemini | ollama")
    fault_rate: float = Field(default=0.0, ge=0.0, le=1.0,
                              description="model fault injection rate, for demonstrations")
    budget: float = Field(default=7.0, gt=0.0)
    repair_rounds: int = Field(default=1, ge=0, le=3)


@router.get("/cases")
def get_cases(split: Optional[str] = None, limit: Optional[int] = Query(default=None)) -> dict:
    snapshot = _snapshot()
    cases = list_cases(snapshot, split=split, limit=limit)
    conn = duckdb.connect(str(snapshot), read_only=True)
    try:
        labels = {
            row[0]: {"gold_is_fraud": bool(row[1]), "gold_typology": row[2]}
            for row in conn.execute(
                "SELECT case_id, gold_is_fraud, gold_typology FROM case_gold_labels"
            ).fetchall()
        }
    finally:
        conn.close()
    for case in cases:
        case.update(labels.get(case["case_id"], {}))
    return {"count": len(cases), "cases": cases}


def _investigate(case_id: str, request: InvestigateRequest) -> Any:
    snapshot = _snapshot()
    backend = (MockBackend(faults={f: request.fault_rate for f in DEFAULT_RATES}
                           if request.fault_rate else {})
               if request.backend == "mock" else build_backend(request.backend))
    ledger_path = _ledger_dir() / f"{case_id}.jsonl"
    ledger_path.unlink(missing_ok=True)
    try:
        return run_case(snapshot, case_id, backend, budget=request.budget,
                        repair_rounds=request.repair_rounds, ledger_path=ledger_path)
    except SystemExit as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/cases/{case_id}/investigate")
def investigate(case_id: str, request: InvestigateRequest | None = None) -> dict:
    run = _investigate(case_id, request or InvestigateRequest())
    return {
        "case_id": case_id,
        "report": run.report.to_dict(),
        "report_text": run.report.as_text(),
        "stats": run.stats,
        "violations": [v.to_dict() for v in run.violations],
    }


@router.get("/cases/{case_id}/report")
def get_report(case_id: str, fault_rate: float = 0.0) -> dict:
    run = _investigate(case_id, InvestigateRequest(fault_rate=fault_rate))
    return {"case_id": case_id, "report": run.report.to_dict(),
            "report_text": run.report.as_text(),
            "violations": [v.to_dict() for v in run.violations]}


def _bank_view(case_id: str) -> dict:
    """The case as a bank screen: who the accounts are and how money moved.

    The walkthrough needs something recognisable before any of the machinery
    appears, so this returns the people and the ledger lines rather than
    claims and verdicts.
    """
    snapshot = _snapshot()
    conn = duckdb.connect(str(snapshot), read_only=True)
    try:
        accounts = [
            {"account_id": r[0], "holder_name": r[1], "account_type": r[2],
             "country": r[3], "risk_tier": r[4], "is_subject": bool(r[5])}
            for r in conn.execute(
                """SELECT account_id, holder_name, account_type, country, risk_tier,
                          is_subject FROM accounts WHERE case_id = ?
                   ORDER BY is_subject DESC, account_id""", [case_id]).fetchall()
        ]
        flows = {
            r[0]: {"in_cents": int(r[1] or 0), "out_cents": int(r[2] or 0),
                   "txn_count": int(r[3] or 0)}
            for r in conn.execute(
                """SELECT a.account_id,
                          SUM(CASE WHEN t.dst_account_id = a.account_id THEN t.amount_cents END),
                          SUM(CASE WHEN t.src_account_id = a.account_id THEN t.amount_cents END),
                          COUNT(t.txn_id)
                   FROM accounts a LEFT JOIN transactions t
                     ON t.case_id = a.case_id
                    AND (t.src_account_id = a.account_id OR t.dst_account_id = a.account_id)
                   WHERE a.case_id = ? GROUP BY a.account_id""", [case_id]).fetchall()
        }
        for account in accounts:
            account.update(flows.get(account["account_id"],
                                     {"in_cents": 0, "out_cents": 0, "txn_count": 0}))
        transactions = [
            {"txn_id": r[0], "timestamp": str(r[1]), "src": r[2], "dst": r[3],
             "amount_cents": int(r[4]), "channel": r[5]}
            for r in conn.execute(
                """SELECT txn_id, timestamp, src_account_id, dst_account_id,
                          amount_cents, channel FROM transactions
                   WHERE case_id = ? ORDER BY timestamp""", [case_id]).fetchall()
        ]
        counts = {
            "transactions": len(transactions),
            "accounts": len(accounts),
            "devices": conn.execute(
                "SELECT COUNT(DISTINCT device_id) FROM sessions WHERE case_id = ?",
                [case_id]).fetchone()[0],
            "complaints": conn.execute(
                "SELECT COUNT(*) FROM complaints WHERE case_id = ?", [case_id]).fetchone()[0],
        }
    finally:
        conn.close()
    return {"accounts": accounts, "transactions": transactions[:60], "counts": counts}


@router.get("/cases/{case_id}/bank")
def bank(case_id: str) -> dict:
    return {"case_id": case_id, **_bank_view(case_id)}


def _trace_rows(run) -> list[dict]:
    published = run.publishable_ids()
    rows = []
    for claim in run.claims:
        result = run.results.get(claim.claim_id)
        check = run.checks.get(claim.claim_id)
        rows.append({
            "claim_id": claim.claim_id,
            "claim_type": claim.claim_type.value,
            "source_agent": claim.source_agent,
            "predicate": claim.predicate,
            "asserted_value": claim.expected_value,
            "observed_value": result.observed_result if result else None,
            "verdict": result.verdict.value if result else None,
            "explanation": result.explanation if result else "",
            "cited_rows": [ref.row_id for ref in claim.evidence_refs],
            "citation_ok": check.ok if check else None,
            "citation_reason": check.reason if check else "",
            "supporting_claim_ids": list(claim.supporting_claim_ids),
            "published": claim.claim_id in published,
        })
    return rows


@router.post("/cases/{case_id}/demo")
def demo(case_id: str, request: InvestigateRequest | None = None) -> dict:
    """Everything the dashboard needs, from a single pipeline run.

    The report and the claim trace must come from the *same* investigation or
    the two panels would disagree whenever faults are being injected, so they
    are produced together here rather than by separate endpoints.
    """
    run = _investigate(case_id, request or InvestigateRequest())
    ledger_path = _ledger_dir() / f"{case_id}.jsonl"
    ledger_entries: list[dict] = []
    ledger_valid: bool | None = None
    if ledger_path.exists():
        ledger = ProvenanceLedger.load(ledger_path)
        validation = validate_chain(ledger_path)
        ledger_valid = validation.valid
        ledger_entries = [
            {"sequence_number": entry.sequence_number, "actor": entry.actor,
             "operation": entry.operation, "current_hash": entry.current_hash}
            for entry in ledger.entries
        ]
    return {
        "case_id": case_id,
        "subject_account_id": run.subject_account_id,
        "bank": _bank_view(case_id),
        "agents": [
            {"agent": entry.get("agent"), "claims": entry.get("claims"),
             "evidence_calls": entry.get("evidence_calls"), "cost": entry.get("cost")}
            for entry in run.stats["planner_log"] if "agent" in entry
        ],
        "report": run.report.to_dict(),
        "report_text": run.report.as_text(),
        "trace": _trace_rows(run),
        "stats": run.stats,
        "violations": [v.to_dict() for v in run.violations],
        "ledger": {"valid": ledger_valid, "entries": ledger_entries,
                   "total_entries": len(ledger_entries)},
    }


@router.post("/cases/{case_id}/ledger/tamper")
def tamper(case_id: str) -> dict:
    """Edit one past ledger entry and show the chain localise the edit.

    Operates on a copy, so the case's real ledger is left intact.
    """
    from pvfic.cli import tamper_test

    path = _ledger_dir() / f"{case_id}.jsonl"
    if not path.exists():
        raise HTTPException(status_code=404,
                            detail=f"no ledger for {case_id}; run the investigation first")
    return tamper_test(path)


@router.get("/cases/{case_id}/trace")
def get_trace(case_id: str, fault_rate: float = 0.0) -> dict:
    """Every claim with its verdict and citation check: the audit view."""
    run = _investigate(case_id, InvestigateRequest(fault_rate=fault_rate))
    return {"case_id": case_id, "claims": _trace_rows(run), "stats": run.stats}


@router.get("/cases/{case_id}/evidence")
def get_evidence_log(case_id: str, limit: int = 200) -> dict:
    """The recorded evidence calls, newest last."""
    log_path = get_settings().resolved_data_dir / "evidence_log" / "evidence_calls.jsonl"
    if not log_path.exists():
        return {"case_id": case_id, "calls": []}
    calls = []
    for line in log_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            entry = json.loads(line)
        except json.JSONDecodeError:
            continue
        if entry.get("args", {}).get("case_id") == case_id:
            calls.append(entry)
    return {"case_id": case_id, "calls": calls[-limit:]}


@router.get("/cases/{case_id}/ledger")
def get_ledger(case_id: str) -> dict:
    path = _ledger_dir() / f"{case_id}.jsonl"
    if not path.exists():
        raise HTTPException(status_code=404,
                            detail=f"no ledger for {case_id}; run the investigation first")
    ledger = ProvenanceLedger.load(path)
    validation = validate_chain(path)
    return {
        "case_id": case_id,
        "valid": validation.valid,
        "message": validation.message,
        "total_entries": validation.total_entries,
        "entries": [entry.model_dump(mode="json") for entry in ledger.entries],
    }
