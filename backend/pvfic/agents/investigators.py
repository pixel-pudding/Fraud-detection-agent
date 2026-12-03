"""The five investigation agents.

Each one reads a different slice of the case and emits a different kind of
claim. None of them writes a sentence that reaches the report.

    profile       account and KYC facts                      LOOKUP
    timeline      flows, totals and the pass-through gap     AGGREGATE, TEMPORAL
    typology      formal fraud patterns                      MOTIF
    graph_risk    structural risk, stated as an inference    AGGREGATE + INFER
    cross_source  complaints and shared devices              LOOKUP, LINK
"""
from __future__ import annotations

import math
from datetime import datetime

from pvfic.agents.base import Agent, AgentContext, ClaimIds, build_claim
from pvfic.bench.schemas import Typology
from pvfic.claims.schemas import Claim, ClaimType

HOUR_BUCKETS = (1.0, 4.0, 12.0, 24.0, 48.0, 72.0)


class ProfileAgent(Agent):
    name, cost, expected_yield = "profile", 0.5, 3.0

    def probe(self, ctx: AgentContext) -> dict:
        account, account_call = ctx.evidence.account(ctx.subject_account_id)
        kyc, kyc_call = ctx.evidence.kyc(ctx.subject_account_id)
        return {"account": account, "kyc": kyc,
                "_calls": {"account": account_call, "kyc": kyc_call}}

    def draft(self, ctx: AgentContext, probe: dict, nid: ClaimIds) -> list[Claim]:
        out: list[Claim] = []
        account, kyc = probe["account"], probe["kyc"]
        if account:
            call = probe["_calls"]["account"]
            for field_name in ("account_type", "risk_tier", "country"):
                out.append(build_claim(
                    nid, ctx, ClaimType.LOOKUP, ctx.subject_account_id,
                    f"accounts.{field_name}", account[field_name],
                    {"kind": "LOOKUP", "table": "accounts",
                     "record_id": ctx.subject_account_id, "field": field_name,
                     "expected_value": account[field_name]},
                    self.name, calls=[call]))
        if kyc:
            call = probe["_calls"]["kyc"]
            out.append(build_claim(
                nid, ctx, ClaimType.LOOKUP, ctx.subject_account_id,
                "kyc.verification_status", kyc["verification_status"],
                {"kind": "LOOKUP", "table": "kyc", "record_id": kyc["kyc_id"],
                 "field": "verification_status",
                 "expected_value": kyc["verification_status"]},
                self.name, calls=[call]))
        return out


class TimelineAgent(Agent):
    name, cost, expected_yield = "timeline", 1.0, 6.0

    METRICS = (
        ("sum_amount_cents", "incoming"),
        ("sum_amount_cents", "outgoing"),
        ("count_txns", "both"),
        ("max_amount_cents", "outgoing"),
        ("distinct_counterparties", "incoming"),
    )

    def probe(self, ctx: AgentContext) -> dict:
        subject = ctx.subject_account_id
        rows, rows_call = ctx.evidence.txns(subject, "both",
                                            ctx.window_start, ctx.window_end)
        aggregates = {}
        for metric, direction in self.METRICS:
            value, call = ctx.evidence.agg(subject, metric, direction,
                                           ctx.window_start, ctx.window_end)
            aggregates[f"{metric}:{direction}"] = {"value": value, "_call": call}
        incoming = [r for r in rows if r["dst_account_id"] == subject]
        pair = None
        if incoming:
            largest = max(incoming, key=lambda r: r["amount_cents"])
            later = [r for r in rows
                     if r["src_account_id"] == subject and r["timestamp"] >= largest["timestamp"]]
            if later:
                first_out = min(later, key=lambda r: r["timestamp"])
                gap = (first_out["timestamp"] - largest["timestamp"]).total_seconds() / 3600
                pair = {"inbound": largest, "outbound": first_out, "gap_hours": round(gap, 3)}
        return {"transaction_count": len(rows), "aggregates":
                {k: v["value"] for k, v in aggregates.items()},
                "dispersal_pair": None if pair is None else
                {"inbound_txn_id": pair["inbound"]["txn_id"],
                 "outbound_txn_id": pair["outbound"]["txn_id"],
                 "gap_hours": pair["gap_hours"]},
                "_aggregates": aggregates, "_pair": pair, "_rows_call": rows_call}

    def draft(self, ctx: AgentContext, probe: dict, nid: ClaimIds) -> list[Claim]:
        out: list[Claim] = []
        for metric, direction in self.METRICS:
            entry = probe["_aggregates"][f"{metric}:{direction}"]
            value, call = entry["value"], entry["_call"]
            if value == 0:
                continue
            out.append(build_claim(
                nid, ctx, ClaimType.AGGREGATE, ctx.subject_account_id,
                f"{metric}({direction})", value,
                {"kind": "AGGREGATE", "account_id": ctx.subject_account_id,
                 "direction": direction, "metric": metric,
                 "window_start": ctx.window_start, "window_end": ctx.window_end,
                 "expected_value": value},
                self.name, calls=[call]))
        pair = probe["_pair"]
        if pair is not None and pair["gap_hours"] <= HOUR_BUCKETS[-1]:
            limit = next(h for h in HOUR_BUCKETS if pair["gap_hours"] <= h)
            inbound_call = ctx.evidence.get_txn(pair["inbound"]["txn_id"])[1]
            outbound_call = ctx.evidence.get_txn(pair["outbound"]["txn_id"])[1]
            out.append(build_claim(
                nid, ctx, ClaimType.TEMPORAL, ctx.subject_account_id,
                f"pass_through_within_{limit:g}h", True,
                {"kind": "TEMPORAL", "relation": "within_window_hours",
                 "primary_txn_id": pair["inbound"]["txn_id"],
                 "secondary_txn_id": pair["outbound"]["txn_id"],
                 "max_hours": limit, "expected_bool": True},
                self.name, calls=[inbound_call, outbound_call]))
        return out


class TypologyAgent(Agent):
    name, cost, expected_yield = "typology", 2.0, 4.0

    def probe(self, ctx: AgentContext) -> dict:
        results = ctx.evidence.scan_typologies(ctx.subject_account_id)
        calls = {c.args.get("typology"): c for c in ctx.evidence.calls
                 if c.tool == "motif_match"}
        return {"typologies": [{"typology": r.typology.value, "satisfied": r.satisfied,
                                "reason": r.reason,
                                "matched_txn_ids": r.matched_txn_ids[:20]}
                               for r in results],
                "_results": results, "_calls": calls}

    def draft(self, ctx: AgentContext, probe: dict, nid: ClaimIds) -> list[Claim]:
        out: list[Claim] = []
        for result in probe["_results"]:
            if not result.satisfied:
                continue
            call = probe["_calls"].get(result.typology.value)
            out.append(build_claim(
                nid, ctx, ClaimType.MOTIF, ctx.subject_account_id,
                f"typology({result.typology.value})", True,
                {"kind": "MOTIF", "subject_account_id": ctx.subject_account_id,
                 "typology": result.typology,
                 "candidate_txn_ids": list(result.matched_txn_ids),
                 "candidate_device_ids": list(result.matched_device_ids)},
                self.name, calls=[call] if call else []))
        return out


class GraphRiskAgent(Agent):
    """Structural risk, admitted only as an inference over verified aggregates.

    The score is never stated as a fact. Its inputs are emitted as AGGREGATE
    claims the verifier re-executes, and the score itself becomes an INFER
    claim whose support set is those claims. When PyTorch Geometric is
    installed, ``pvfic.graph.inference`` can supply the score instead of the
    structural fallback; the claim contract does not change either way.
    """

    name, cost, expected_yield = "graph_risk", 1.5, 3.0

    FEATURES = (
        ("count_txns", "incoming"),
        ("count_txns", "outgoing"),
        ("sum_amount_cents", "incoming"),
        ("sum_amount_cents", "outgoing"),
        ("distinct_counterparties", "both"),
    )

    def probe(self, ctx: AgentContext) -> dict:
        features = {}
        for metric, direction in self.FEATURES:
            value, call = ctx.evidence.agg(ctx.subject_account_id, metric, direction,
                                           ctx.window_start, ctx.window_end)
            features[f"{metric}:{direction}"] = {"value": value, "_call": call}
        plain = {k: v["value"] for k, v in features.items()}
        return {"features": plain, "risk": self._score(plain),
                "model": self._model_name(), "_features": features}

    @staticmethod
    def _model_name() -> str:
        try:                                            # optional heavy dependency
            import torch  # noqa: F401
            import torch_geometric  # noqa: F401
        except Exception:
            return "structural-indicator (PyTorch Geometric not installed)"
        return "structural-indicator (GNN available; wire pvfic.graph.inference here)"

    @staticmethod
    def _score(f: dict[str, int]) -> dict:
        """A documented function of the aggregates, not a learned model."""
        inflow = f.get("sum_amount_cents:incoming", 0)
        outflow = f.get("sum_amount_cents:outgoing", 0)
        fan = f.get("distinct_counterparties:both", 0)
        pass_through = min(inflow, outflow) / max(inflow, outflow, 1)
        spread = min(fan / 8.0, 1.0)
        volume = min(math.log1p(max(inflow, outflow)) / math.log1p(50_000_00), 1.0)
        indicator = round(0.5 * pass_through + 0.3 * spread + 0.2 * volume, 3)
        return {"indicator": indicator, "pass_through_ratio": round(pass_through, 3),
                "counterparty_spread": round(spread, 3), "volume_term": round(volume, 3)}

    def draft(self, ctx: AgentContext, probe: dict, nid: ClaimIds) -> list[Claim]:
        out: list[Claim] = []
        support: list[str] = []
        for metric, direction in self.FEATURES:
            entry = probe["_features"][f"{metric}:{direction}"]
            if entry["value"] == 0:
                continue
            claim = build_claim(
                nid, ctx, ClaimType.AGGREGATE, ctx.subject_account_id,
                f"feature:{metric}({direction})", entry["value"],
                {"kind": "AGGREGATE", "account_id": ctx.subject_account_id,
                 "direction": direction, "metric": metric,
                 "window_start": ctx.window_start, "window_end": ctx.window_end,
                 "expected_value": entry["value"]},
                self.name, calls=[entry["_call"]])
            out.append(claim)
            support.append(claim.claim_id)
        if len(support) < 2:
            return out
        risk = probe["risk"]
        out.append(build_claim(
            nid, ctx, ClaimType.INFER, ctx.subject_account_id,
            "structural_risk_indicator", None,
            {"kind": "INFER", "subject_account_id": ctx.subject_account_id,
             "typology": Typology.BENIGN,
             "conclusion": (
                 f"structural risk indicator {risk['indicator']:.2f} on a 0-1 scale "
                 f"(pass-through ratio {risk['pass_through_ratio']:.2f}, counterparty "
                 f"spread {risk['counterparty_spread']:.2f}); source: {probe['model']}"),
             "required_min_verified_claims": 2, "require_no_disputes": True},
            self.name, supporting_claim_ids=support))
        return out


class CrossSourceAgent(Agent):
    name, cost, expected_yield = "cross_source", 1.0, 2.5

    def probe(self, ctx: AgentContext) -> dict:
        neighbors, _ = ctx.evidence.neighbors(ctx.subject_account_id)
        accounts = [ctx.subject_account_id, *neighbors]
        complaints, complaints_call = ctx.evidence.complaint_search(accounts)
        sessions, sessions_call = ctx.evidence.device_link(ctx.subject_account_id)
        shared: list[dict] = []
        for device_id in sorted({s["device_id"] for s in sessions}):
            others, _ = ctx.evidence.device_link(ctx.subject_account_id)
            peers = ctx.evidence.conn.execute(
                "SELECT DISTINCT account_id FROM sessions WHERE case_id = ? AND device_id = ?",
                [ctx.case_id, device_id],
            ).fetchall()
            peer_ids = sorted({str(r[0]) for r in peers})
            if len(peer_ids) >= 2:
                shared.append({"device_id": device_id, "accounts": peer_ids})
        return {"complaints": [{"complaint_id": c["complaint_id"],
                                "account_id": c["account_id"],
                                "claimant_type": c["claimant_type"]} for c in complaints],
                "shared_devices": shared, "neighbor_count": len(neighbors),
                "_complaints": complaints, "_complaints_call": complaints_call,
                "_sessions_call": sessions_call}

    def draft(self, ctx: AgentContext, probe: dict, nid: ClaimIds) -> list[Claim]:
        out: list[Claim] = []
        for complaint in probe["_complaints"][:3]:
            out.append(build_claim(
                nid, ctx, ClaimType.LOOKUP, complaint["account_id"],
                "complaints.claimant_type", complaint["claimant_type"],
                {"kind": "LOOKUP", "table": "complaints",
                 "record_id": complaint["complaint_id"], "field": "claimant_type",
                 "expected_value": complaint["claimant_type"]},
                self.name, calls=[probe["_complaints_call"]],
                refs=[ref for ref in probe["_complaints_call"].refs()
                      if ref.row_id == complaint["complaint_id"]]))
        for entry in probe["shared_devices"][:2]:
            peers = [a for a in entry["accounts"] if a != ctx.subject_account_id]
            from pvfic.claims.schemas import EvidenceReference
            out.append(build_claim(
                nid, ctx, ClaimType.LINK, ctx.subject_account_id,
                f"shared_device({entry['device_id']})", True,
                {"kind": "LINK", "link_kind": "shared_device",
                 "src_account_id": ctx.subject_account_id,
                 "dst_account_id": peers[0] if peers else None,
                 "device_id": entry["device_id"], "expected_exists": True},
                self.name,
                refs=[EvidenceReference(source_table="devices",
                                        row_id=entry["device_id"])]))
        return out


def default_agents() -> list[Agent]:
    return [ProfileAgent(), TimelineAgent(), TypologyAgent(),
            GraphRiskAgent(), CrossSourceAgent()]
