"""Typed, logged, replayable Evidence API (Stage A).

Agents never touch DuckDB directly. Every read of the case snapshot goes
through this class, which returns typed rows, records the row IDs it touched,
and appends a JSONL line through :mod:`pvfic.evidence.logger`. Three things
follow from that:

* a claim can cite the exact evidence call that produced its numbers
  (``evidence_call_ids``), so a reviewer can replay the read;
* the investigation trace shown in the dashboard is a real log, not a
  reconstruction;
* the arithmetic here is written independently of
  :mod:`pvfic.verify.verifier`, so an honest claim has to survive two
  separately written code paths before it reaches a report.

That last point matters for the research claim: agreement between the agent's
number and the verifier's number is a cross-check, not a tautology.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Literal, Optional, Sequence

import duckdb

from pvfic.bench.schemas import SessionRecord, TransactionRecord, Typology
from pvfic.bench.typologies import (
    DEFAULT_TYPOLOGY_THRESHOLDS,
    TypologyEvaluation,
    evaluate_typology,
)
from pvfic.claims.schemas import EvidenceReference
from pvfic.evidence.logger import log_evidence_call

Direction = Literal["incoming", "outgoing", "both"]
Metric = Literal[
    "sum_amount_cents",
    "count_txns",
    "distinct_counterparties",
    "avg_amount_cents",
    "max_amount_cents",
]
SOURCE_TABLES = ("transactions", "accounts", "devices", "sessions", "kyc", "complaints")


@dataclass(frozen=True)
class EvidenceCall:
    """One recorded read of the snapshot."""

    call_id: str
    tool: str
    args: dict[str, Any]
    value: Any
    row_ids: tuple[str, ...]
    source_table: str

    def refs(self, limit: int | None = None) -> list[EvidenceReference]:
        """Citations for the rows this call touched."""
        ids = self.row_ids if limit is None else self.row_ids[:limit]
        return [
            EvidenceReference(
                source_table=self.source_table, row_id=rid, evidence_call_id=self.call_id
            )
            for rid in ids
        ]


@dataclass
class EvidenceAPI:
    """Read-only, logged access to one case inside the DuckDB snapshot."""

    snapshot_path: Path
    case_id: str
    log_path: Optional[Path] = None
    calls: list[EvidenceCall] = field(default_factory=list)
    _conn: Any = None
    _seq: int = 0

    def __post_init__(self) -> None:
        self.snapshot_path = Path(self.snapshot_path)

    @property
    def conn(self):
        if self._conn is None:
            self._conn = duckdb.connect(str(self.snapshot_path), read_only=True)
        return self._conn

    def close(self) -> None:
        if self._conn is not None:
            self._conn.close()
            self._conn = None

    # ---------------------------------------------------------------- record

    def _record(self, tool: str, args: dict, value: Any, row_ids: Sequence[str],
                source_table: str) -> EvidenceCall:
        self._seq += 1
        call = EvidenceCall(
            call_id=f"EV-{self.case_id}-{self._seq:04d}",
            tool=tool, args=args, value=value,
            row_ids=tuple(row_ids), source_table=source_table,
        )
        self.calls.append(call)
        kwargs = {"log_path": self.log_path} if self.log_path else {}
        log_evidence_call(
            tool=tool,
            args={"case_id": self.case_id, "call_id": call.call_id, **args},
            result={"value": value, "row_ids": list(call.row_ids)[:50],
                    "row_count": len(call.row_ids)},
            **kwargs,
        )
        return call

    # ------------------------------------------------------------- lookups

    def case(self) -> dict | None:
        row = self.conn.execute(
            "SELECT case_id, split, case_date, subject_account_id FROM cases WHERE case_id = ?",
            [self.case_id],
        ).fetchone()
        if row is None:
            return None
        return {"case_id": row[0], "split": row[1], "case_date": row[2],
                "subject_account_id": row[3]}

    def account(self, account_id: str) -> tuple[dict | None, EvidenceCall]:
        row = self.conn.execute(
            """SELECT account_id, holder_name, account_type, opened_at, country,
                      risk_tier, declared_income_cents, is_subject, kyc_id
               FROM accounts WHERE case_id = ? AND account_id = ?""",
            [self.case_id, account_id],
        ).fetchone()
        value = None if row is None else {
            "account_id": row[0], "holder_name": row[1], "account_type": row[2],
            "opened_at": row[3], "country": row[4], "risk_tier": row[5],
            "declared_income_cents": int(row[6]), "is_subject": bool(row[7]),
            "kyc_id": row[8],
        }
        return value, self._record("account", {"account_id": account_id}, value,
                                   [account_id] if value else [], "accounts")

    def kyc(self, account_id: str) -> tuple[dict | None, EvidenceCall]:
        row = self.conn.execute(
            """SELECT kyc_id, verification_status, id_document_type, address_region,
                      occupation_category FROM kyc WHERE case_id = ? AND account_id = ?""",
            [self.case_id, account_id],
        ).fetchone()
        value = None if row is None else {
            "kyc_id": row[0], "verification_status": row[1], "id_document_type": row[2],
            "address_region": row[3], "occupation_category": row[4],
        }
        return value, self._record("kyc", {"account_id": account_id}, value,
                                   [value["kyc_id"]] if value else [], "kyc")

    def get_txn(self, txn_id: str) -> tuple[dict | None, EvidenceCall]:
        row = self.conn.execute(
            """SELECT txn_id, src_account_id, dst_account_id, amount_cents, currency,
                      timestamp, channel, device_id, memo, is_suspicious
               FROM transactions WHERE case_id = ? AND txn_id = ?""",
            [self.case_id, txn_id],
        ).fetchone()
        value = None if row is None else {
            "txn_id": row[0], "src_account_id": row[1], "dst_account_id": row[2],
            "amount_cents": int(row[3]), "currency": row[4], "timestamp": row[5],
            "channel": row[6], "device_id": row[7], "memo": row[8],
            "is_suspicious": bool(row[9]),
        }
        return value, self._record("get_txn", {"txn_id": txn_id}, value,
                                   [txn_id] if value else [], "transactions")

    # --------------------------------------------------------- transactions

    def _direction_clause(self, direction: Direction) -> tuple[str, list[Any]]:
        if direction == "incoming":
            return "AND dst_account_id = ?", []
        if direction == "outgoing":
            return "AND src_account_id = ?", []
        return "AND (src_account_id = ? OR dst_account_id = ?)", []

    def txns(self, account_id: str, direction: Direction = "both",
             window_start: datetime | None = None, window_end: datetime | None = None,
             channel: str | None = None) -> tuple[list[dict], EvidenceCall]:
        clause, _ = self._direction_clause(direction)
        binds: list[Any] = [self.case_id]
        binds += [account_id] if direction in ("incoming", "outgoing") else [account_id, account_id]
        extra = ""
        if window_start is not None:
            extra += " AND timestamp >= ?"; binds.append(window_start)
        if window_end is not None:
            extra += " AND timestamp <= ?"; binds.append(window_end)
        if channel is not None:
            extra += " AND channel = ?"; binds.append(channel)
        rows = self.conn.execute(
            f"""SELECT txn_id, src_account_id, dst_account_id, amount_cents, timestamp,
                       channel, device_id, memo
                FROM transactions WHERE case_id = ? {clause} {extra}
                ORDER BY timestamp ASC""",
            binds,
        ).fetchall()
        value = [{"txn_id": r[0], "src_account_id": r[1], "dst_account_id": r[2],
                  "amount_cents": int(r[3]), "timestamp": r[4], "channel": r[5],
                  "device_id": r[6], "memo": r[7]} for r in rows]
        args = {"account_id": account_id, "direction": direction, "channel": channel}
        return value, self._record("txns", args, {"count": len(value)},
                                   [v["txn_id"] for v in value], "transactions")

    def agg(self, account_id: str, metric: Metric, direction: Direction = "both",
            window_start: datetime | None = None,
            window_end: datetime | None = None) -> tuple[int, EvidenceCall]:
        """Aggregate over the case's transactions.

        Deliberately computed here in Python from the rows, while
        ``pvfic.verify.verifier`` computes the same aggregate in SQL. Two
        independent paths to the same number.
        """
        rows, _ = self.txns(account_id, direction, window_start, window_end)
        amounts = [r["amount_cents"] for r in rows]
        if metric == "count_txns":
            value = len(rows)
        elif metric == "sum_amount_cents":
            value = sum(amounts)
        elif metric == "max_amount_cents":
            value = max(amounts) if amounts else 0
        elif metric == "avg_amount_cents":
            value = int(sum(amounts) / len(amounts)) if amounts else 0
        elif metric == "distinct_counterparties":
            if direction == "incoming":
                value = len({r["src_account_id"] for r in rows})
            elif direction == "outgoing":
                value = len({r["dst_account_id"] for r in rows})
            else:
                value = len({r["dst_account_id"] if r["src_account_id"] == account_id
                             else r["src_account_id"] for r in rows})
        else:
            raise ValueError(f"unknown metric {metric!r}")
        args = {"account_id": account_id, "metric": metric, "direction": direction}
        return int(value), self._record("agg", args, int(value),
                                        [r["txn_id"] for r in rows], "transactions")

    def neighbors(self, account_id: str) -> tuple[list[str], EvidenceCall]:
        rows, _ = self.txns(account_id, "both")
        found = sorted({r["dst_account_id"] if r["src_account_id"] == account_id
                        else r["src_account_id"] for r in rows})
        return found, self._record("neighbors", {"account_id": account_id},
                                   {"count": len(found)}, found, "accounts")

    # ---------------------------------------------------------- devices etc.

    def device_link(self, account_id: str,
                    other_account_id: str | None = None) -> tuple[list[dict], EvidenceCall]:
        """Sessions tying an account to its devices, or two accounts to one device."""
        if other_account_id is None:
            rows = self.conn.execute(
                """SELECT session_id, account_id, device_id, ip_prefix, started_at
                   FROM sessions WHERE case_id = ? AND account_id = ?""",
                [self.case_id, account_id],
            ).fetchall()
        else:
            rows = self.conn.execute(
                """SELECT s.session_id, s.account_id, s.device_id, s.ip_prefix, s.started_at
                   FROM sessions s
                   WHERE s.case_id = ? AND s.account_id IN (?, ?)
                     AND s.device_id IN (
                        SELECT device_id FROM sessions
                        WHERE case_id = ? AND account_id = ?
                        INTERSECT
                        SELECT device_id FROM sessions
                        WHERE case_id = ? AND account_id = ?)""",
                [self.case_id, account_id, other_account_id, self.case_id, account_id,
                 self.case_id, other_account_id],
            ).fetchall()
        value = [{"session_id": r[0], "account_id": r[1], "device_id": r[2],
                  "ip_prefix": r[3], "started_at": r[4]} for r in rows]
        args = {"account_id": account_id, "other_account_id": other_account_id}
        return value, self._record("device_link", args, {"count": len(value)},
                                   [v["session_id"] for v in value], "sessions")

    def complaint_search(self, account_ids: Sequence[str]) -> tuple[list[dict], EvidenceCall]:
        if not account_ids:
            return [], self._record("complaint_search", {"account_ids": []}, {"count": 0},
                                    [], "complaints")
        marks = ",".join("?" * len(account_ids))
        rows = self.conn.execute(
            f"""SELECT complaint_id, account_id, filed_at, claimant_type, reported_txn_id,
                       reported_amount_cents, reported_date, narrative, source_reliability
                FROM complaints WHERE case_id = ? AND account_id IN ({marks})""",
            [self.case_id, *account_ids],
        ).fetchall()
        value = [{"complaint_id": r[0], "account_id": r[1], "filed_at": r[2],
                  "claimant_type": r[3], "reported_txn_id": r[4],
                  "reported_amount_cents": r[5], "reported_date": r[6],
                  "narrative": r[7], "source_reliability": r[8]} for r in rows]
        return value, self._record("complaint_search", {"account_ids": list(account_ids)},
                                   {"count": len(value)},
                                   [v["complaint_id"] for v in value], "complaints")

    # ------------------------------------------------------------- typology

    def _records(self) -> tuple[list[TransactionRecord], list[SessionRecord]]:
        txn_rows = self.conn.execute(
            """SELECT txn_id, case_id, src_account_id, dst_account_id, amount_cents,
                      currency, timestamp, channel, device_id, memo, is_suspicious
               FROM transactions WHERE case_id = ? ORDER BY timestamp ASC""",
            [self.case_id],
        ).fetchall()
        txns = [TransactionRecord(
            txn_id=r[0], case_id=r[1], src_account_id=r[2], dst_account_id=r[3],
            amount_cents=int(r[4]), currency=r[5],
            timestamp=r[6] if isinstance(r[6], datetime) else datetime.fromisoformat(str(r[6])),
            channel=r[7], device_id=r[8], memo=r[9], is_suspicious=bool(r[10]),
        ) for r in txn_rows]
        sess_rows = self.conn.execute(
            """SELECT session_id, case_id, account_id, device_id, ip_prefix,
                      started_at, ended_at, geo_region
               FROM sessions WHERE case_id = ?""",
            [self.case_id],
        ).fetchall()
        sessions = [SessionRecord(
            session_id=r[0], case_id=r[1], account_id=r[2], device_id=r[3], ip_prefix=r[4],
            started_at=r[5] if isinstance(r[5], datetime) else datetime.fromisoformat(str(r[5])),
            ended_at=r[6] if isinstance(r[6], datetime) else datetime.fromisoformat(str(r[6])),
            geo_region=r[7],
        ) for r in sess_rows]
        return txns, sessions

    def motif_match(self, typology: Typology,
                    subject_account_id: str) -> tuple[TypologyEvaluation, EvidenceCall]:
        """Run one typology detector. The same function the verifier re-runs."""
        txns, sessions = self._records()
        result = evaluate_typology(
            typology, subject_account_id=subject_account_id, transactions=txns,
            sessions=sessions, thresholds=DEFAULT_TYPOLOGY_THRESHOLDS,
        )
        args = {"typology": typology.value, "subject_account_id": subject_account_id}
        return result, self._record(
            "motif_match", args,
            {"satisfied": result.satisfied, "reason": result.reason},
            result.matched_txn_ids, "transactions",
        )

    def scan_typologies(self, subject_account_id: str) -> list[TypologyEvaluation]:
        """Every non-benign typology, evaluated once for the subject."""
        out = []
        for typ in Typology:
            if typ is Typology.BENIGN:
                continue
            result, _call = self.motif_match(typ, subject_account_id)
            out.append(result)
        return out
