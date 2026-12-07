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

export interface BankAccount {
  account_id: string;
  holder_name: string;
  account_type: string;
  country: string;
  risk_tier: string;
  is_subject: boolean;
  in_cents: number;
  out_cents: number;
  txn_count: number;
}

export interface BankTxn {
  txn_id: string;
  timestamp: string;
  src: string;
  dst: string;
  amount_cents: number;
  channel: string;
}

export interface BankView {
  accounts: BankAccount[];
  transactions: BankTxn[];
  counts: { transactions: number; accounts: number; devices: number; complaints: number };
}

export interface AgentRunSummary {
  agent: string;
  claims: number;
  evidence_calls: number;
  cost: number;
}

export interface DemoRun {
  bank: BankView;
  agents: AgentRunSummary[];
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

/** Recorded runs, used when no backend is reachable.
 *
 * The hosted copy of this dashboard has no Python process behind it, so the
 * same components replay runs captured from the real pipeline. Everything the
 * page shows is output of an actual investigation either way; only the source
 * differs, and the header says which one is in use.
 */
let recorded: Promise<RecordedBundle> | null = null;
export let usingRecorded = false;

interface RecordedBundle {
  cases: CaseSummary[];
  runs: Record<string, DemoRun & { tamper: TamperResult }>;
}

function loadRecorded(): Promise<RecordedBundle> {
  if (!recorded) {
    recorded = fetch(`${import.meta.env.BASE_URL}runs.json`).then((response) => {
      if (!response.ok) throw new Error("no recorded runs available");
      return response.json() as Promise<RecordedBundle>;
    });
  }
  return recorded;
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
  async cases(limit = 40): Promise<{ count: number; cases: CaseSummary[] }> {
    try {
      return await request<{ count: number; cases: CaseSummary[] }>(`/cases?limit=${limit}`);
    } catch {
      const bundle = await loadRecorded();
      usingRecorded = true;
      return { count: bundle.cases.length, cases: bundle.cases };
    }
  },

  async run(caseId: string, faultRate: number): Promise<DemoRun> {
    if (!usingRecorded) {
      try {
        return await request<DemoRun>(`/cases/${caseId}/demo`, {
          method: "POST",
          body: JSON.stringify({ backend: "mock", fault_rate: faultRate }),
        });
      } catch {
        usingRecorded = true;
      }
    }
    const bundle = await loadRecorded();
    const run = bundle.runs[`${caseId}|${faultRate}`];
    if (!run) throw new Error("that combination was not recorded");
    return run;
  },

  async tamper(caseId: string, faultRate: number): Promise<TamperResult> {
    if (!usingRecorded) {
      try {
        return await request<TamperResult>(`/cases/${caseId}/ledger/tamper`,
                                           { method: "POST" });
      } catch {
        usingRecorded = true;
      }
    }
    const bundle = await loadRecorded();
    return bundle.runs[`${caseId}|${faultRate}`].tamper;
  },
};

/** Plain-language labels. The technical word is kept beside them, small. */
export const VERDICT_WORDS: Record<string, { plain: string; tone: string }> = {
  VERIFIED: { plain: "checks out", tone: "ok" },
  REFUTED: { plain: "wrong number", tone: "bad" },
  UNSUPPORTED: { plain: "cannot be checked", tone: "bad" },
  DISPUTED: { plain: "records disagree", tone: "warn" },
  MISCITED: { plain: "wrong proof attached", tone: "bad" },
};

export const AGENT_WORDS: Record<string, { title: string; does: string }> = {
  profile: { title: "Account details", does: "who holds the account, and its KYC status" },
  timeline: { title: "Money flow", does: "what came in, what went out, and how fast" },
  typology: { title: "Known patterns", does: "checks the case against known fraud shapes" },
  graph_risk: { title: "Risk signals", does: "structural features of the account's activity" },
  cross_source: { title: "Complaints and devices", does: "who complained, and who shares a device" },
};

export function money(cents: number): string {
  return "$" + (cents / 100).toLocaleString("en-US", { maximumFractionDigits: 0 });
}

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
