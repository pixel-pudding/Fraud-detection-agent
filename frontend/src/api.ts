/** Typed client for the investigation API. One run, one payload. */

export interface CaseSummary {
  case_id: string;
  split: string;
  subject_account_id: string;
  gold_is_fraud?: boolean;
  gold_typology?: string;
}

export interface ReportLine {
  text: string;
  claim_id: string;
  claim_type: string;
  evidence_row_ids: string[];
}

export interface WithheldClaim {
  claim_id: string;
  claim_type: string;
  status: string;
  source_agent: string;
  reason: string;
  asserted_value: unknown;
}

export interface TraceRow {
  claim_id: string;
  claim_type: string;
  source_agent: string;
  predicate: string;
  asserted_value: unknown;
  observed_value: unknown;
  verdict: string | null;
  explanation: string;
  cited_rows: string[];
  citation_ok: boolean | null;
  citation_reason: string;
  supporting_claim_ids: string[];
  published: boolean;
}

export interface LedgerEntry {
  sequence_number: number;
  actor: string;
  operation: string;
  current_hash: string;
}

export interface RunStats {
  claims: number;
  deduplicated: number;
  findings: number;
  assessment: number;
  withheld: number;
  contradictions: number;
  violations: number;
  faults_injected: number;
  faults_blocked: number;
  citation_failures: number;
  evidence_calls: number;
  ledger_entries: number;
  repair: { attempted: number; recovered: number };
  seconds: number;
}

export interface DemoRun {
  case_id: string;
  subject_account_id: string;
  report: {
    findings: ReportLine[];
    assessment: ReportLine[];
    withheld: WithheldClaim[];
    contradictions: Array<{ contradiction_type?: string; description?: string }>;
    ledger_head: string;
  };
  report_text: string;
  trace: TraceRow[];
  stats: RunStats;
  violations: Array<{ rule: string; detail: string }>;
  ledger: { valid: boolean | null; entries: LedgerEntry[]; total_entries: number };
}

export interface TamperResult {
  entries: number;
  before: { valid: boolean; message: string };
  after: { valid: boolean; message: string };
  edited_entry: number;
  edited_operation: string;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`/api${path}`, {
    headers: { "Content-Type": "application/json" },
    ...init,
  });
  if (!response.ok) {
    const detail = await response.text();
    throw new Error(`${response.status}: ${detail.slice(0, 200)}`);
  }
  return (await response.json()) as T;
}

export const api = {
  cases: (limit = 40) =>
    request<{ count: number; cases: CaseSummary[] }>(`/cases?limit=${limit}`),

  run: (caseId: string, faultRate: number) =>
    request<DemoRun>(`/cases/${caseId}/demo`, {
      method: "POST",
      body: JSON.stringify({ backend: "mock", fault_rate: faultRate }),
    }),

  tamper: (caseId: string) =>
    request<TamperResult>(`/cases/${caseId}/ledger/tamper`, { method: "POST" }),
};

/** Values arrive as integer cents for money metrics; keep them readable. */
export function formatValue(value: unknown, predicate = ""): string {
  if (value === null || value === undefined) return "—";
  if (typeof value === "number") {
    if (predicate.includes("amount_cents")) {
      return `USD ${(value / 100).toLocaleString("en-US", {
        minimumFractionDigits: 2,
        maximumFractionDigits: 2,
      })}`;
    }
    return value.toLocaleString("en-US");
  }
  if (typeof value === "boolean") return value ? "true" : "false";
  if (typeof value === "object") return JSON.stringify(value).slice(0, 80);
  return String(value);
}
