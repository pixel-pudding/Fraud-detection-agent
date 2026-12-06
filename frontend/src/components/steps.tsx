import { AGENT_WORDS, VERDICT_WORDS, money, type DemoRun, type TraceRow } from "../api";
import { plainClaim, plainReason, plainValue } from "./plain";

export const STEPS = [
  { key: "bank", title: "The bank",
    caption: "One account has come up for review. Everything the investigation is allowed to use is on this screen." },
  { key: "read", title: "Five specialists read",
    caption: "Each one reads a different part of the records. None of them may write a word of the report." },
  { key: "claims", title: "They make claims",
    caption: "Instead of writing sentences, each specialist fills in a form: what I claim, the figure, and the records that prove it." },
  { key: "check", title: "A checker re-does the maths",
    caption: "Plain code goes back to the records and works out every figure itself. No AI takes part in this step." },
  { key: "report", title: "The report is written",
    caption: "Only claims that survived become sentences — written from the checker's figures, not the AI's. Everything refused is listed with its reason." },
  { key: "log", title: "Everything is logged",
    caption: "Every step above was written to a tamper-evident logbook, so the file can be re-checked long afterwards." },
] as const;

export function stepItemCount(key: string, run: DemoRun): number {
  const claims = visibleClaims(run).length;
  if (key === "bank") return Math.min(run.bank.accounts.length, 8);
  if (key === "read") return run.agents.length;
  if (key === "claims" || key === "check") return claims;
  if (key === "report") return run.report.findings.length + 1;
  return Math.min(run.ledger.entries.length, 10);
}

/** The walkthrough shows the claims a visitor can follow, not all of them. */
export function visibleClaims(run: DemoRun): TraceRow[] {
  return run.trace.filter((row) => row.claim_type !== "INFER").slice(0, 9);
}

function verdictOf(row: TraceRow) {
  const key = row.verdict === "VERIFIED" && row.citation_ok === false ? "MISCITED"
            : (row.verdict ?? "UNSUPPORTED");
  return { key, ...VERDICT_WORDS[key] };
}

// ------------------------------------------------------------------ steps

export function BankStep({ run, shown }: { run: DemoRun; shown: number }) {
  const accounts = run.bank.accounts.slice(0, 8);
  const counts = run.bank.counts;
  return (
    <div>
      <div className="wk-counts">
        <span><b>{counts.transactions}</b> transfers</span>
        <span><b>{counts.accounts}</b> accounts</span>
        <span><b>{counts.devices}</b> devices</span>
        <span><b>{counts.complaints}</b> complaints</span>
      </div>
      <div className="wk-accounts">
        {accounts.map((account, index) => (
          <div key={account.account_id}
               className={`wk-account${account.is_subject ? " is-subject" : ""}` +
                          `${index < shown ? " wk-rev-in" : " wk-rev-out"}`}>
            {account.is_subject && <span className="wk-badge">Under review</span>}
            <div className="wk-holder">{account.holder_name}</div>
            <div className="wk-acct-id">{account.account_id}</div>
            <div className="wk-acct-meta">{account.account_type} · {account.country}</div>
            <div className="wk-flow">
              <span className="in">in {money(account.in_cents)}</span>
              <span className="out">out {money(account.out_cents)}</span>
            </div>
          </div>
        ))}
      </div>
      <p className="wk-line">
        Account types come from the synthetic data generator, so one of them literally
        reads &ldquo;mule&rdquo;. A real bank would not record that, and nothing in the
        investigation treats it as evidence of anything — it is checked like any other
        field on file.
      </p>
    </div>
  );
}

export function ReadStep({ run, shown }: { run: DemoRun; shown: number }) {
  const total = run.agents.reduce((sum, agent) => sum + (agent.evidence_calls ?? 0), 0);
  return (
    <div>
      <div className="wk-agents">
        {run.agents.map((agent, index) => {
          const words = AGENT_WORDS[agent.agent] ??
            { title: agent.agent, does: "reads part of the records" };
          return (
            <div key={agent.agent} className={`wk-agent ${index < shown ? "wk-rev-in" : "wk-rev-out"}`}>
              <div className="wk-agent-title">{words.title}</div>
              <div className="wk-agent-does">{words.does}</div>
              <div className="wk-agent-reads">{agent.evidence_calls} reads of the records</div>
            </div>
          );
        })}
      </div>
      <p className="wk-line">
        {total} reads in total, every one of them written down. A specialist that reads
        something it never cites leaves a trace too.
      </p>
    </div>
  );
}

export function ClaimsStep({ run, shown, checked }:
                           { run: DemoRun; shown: number; checked: boolean }) {
  const claims = visibleClaims(run);
  const hidden = run.trace.length - claims.length;
  return (
    <div>
      <div className="wk-claims">
        {claims.map((row, index) => {
          const verdict = verdictOf(row);
          const reveal = index < shown;
          const value = plainValue(row.asserted_value, row.predicate);
          return (
            <div key={row.claim_id}
                 className={`wk-claim ${reveal ? "wk-rev-in" : "wk-rev-out"}` +
                            (checked && reveal ? ` checked tone-${verdict.tone}` : "")}>
              <div className="wk-claim-head">
                <span className="wk-claim-what">{plainClaim(row.predicate)}</span>
                {checked && reveal && (
                  <span className={`wk-verdict tone-${verdict.tone}`}>
                    {verdict.tone === "ok" ? "✓" : "✗"} {verdict.plain}
                  </span>
                )}
              </div>
              {value && (
                <div className="wk-claim-value">
                  {checked && reveal && verdict.tone !== "ok" && row.observed_value !== null
                    && String(row.observed_value) !== String(row.asserted_value) ? (
                    <>
                      <s>{value}</s>{" "}
                      <strong>{plainValue(row.observed_value, row.predicate)}</strong>
                    </>
                  ) : value}
                </div>
              )}
              <div className="wk-claim-proof">
                proof: {row.cited_rows.length} record{row.cited_rows.length === 1 ? "" : "s"}
                <span className="wk-tech">{row.predicate}</span>
              </div>
              {checked && reveal && verdict.tone !== "ok" && (
                <div className="wk-claim-why">
                  {plainReason(row.verdict, row.explanation, row.citation_reason, row.predicate)}
                </div>
              )}
            </div>
          );
        })}
      </div>
      {hidden > 0 && (
        <p className="wk-line">
          {hidden} further claims are being handled the same way; they are left off this
          screen so it stays readable.
        </p>
      )}
    </div>
  );
}

export function ReportStep({ run, shown }: { run: DemoRun; shown: number }) {
  const findings = run.report.findings.slice(0, shown);
  // Reasons are grouped: six cards all refused for the same reason read as
  // one fact repeated, not as six findings.
  const predicates = new Map(run.trace.map((row) => [row.claim_id, row.predicate]));
  const grouped = new Map<string, number>();
  for (const item of run.report.withheld) {
    const reason = plainReason(item.status, item.reason, item.reason,
                               predicates.get(item.claim_id) ?? "");
    grouped.set(reason, (grouped.get(reason) ?? 0) + 1);
  }
  const reasons = [...grouped.entries()].sort((a, b) => b[1] - a[1]);
  const refused = run.report.withheld;
  return (
    <div className="wk-report-grid">
      <div className="wk-paper">
        <div className="wk-paper-head">Case file · {run.case_id}</div>
        {findings.length === 0 && <p className="wk-line">Writing…</p>}
        <ol className="wk-paper-list">
          {findings.map((line) => (
            <li key={line.claim_id}>{line.text}</li>
          ))}
        </ol>
        {shown > run.report.findings.length && run.report.assessment.length > 0 && (
          <div className="wk-paper-assess">
            <div className="wk-paper-head">Opinion · not a fact</div>
            {run.report.assessment.map((line) => <p key={line.claim_id}>{line.text}</p>)}
          </div>
        )}
      </div>
      <div className="wk-refused">
        <div className="wk-refused-head">Refused · {refused.length}</div>
        <p className="wk-line">
          Every one of these would have been printed as fact by an ordinary system.
        </p>
        <ul>
          {reasons.slice(0, 7).map(([reason, count]) => (
            <li key={reason}>
              <span className="wk-refused-reason">{reason}</span>
              {count > 1 && <span className="wk-refused-count">&times;{count}</span>}
            </li>
          ))}
          {refused.length === 0 && <li className="wk-line">Nothing was refused in this run.</li>}
        </ul>
      </div>
    </div>
  );
}

export function LogStep({ run, shown, tamper, onTamper }:
    { run: DemoRun; shown: number; tamper: { before: string; after: string; entry: number } | null;
      onTamper: () => void }) {
  return (
    <div>
      <div className="wk-log">
        {run.ledger.entries.slice(0, 10).map((entry, index) => (
          <div key={entry.sequence_number} className={`wk-log-row ${index < shown ? "wk-rev-in" : "wk-rev-out"}`}>
            <span className="wk-log-seq">{entry.sequence_number}</span>
            <span className="wk-log-actor">{entry.actor.replace(/_/g, " ")}</span>
            <span className="wk-log-op">{entry.operation.replace(/_/g, " ")}</span>
            <span className="wk-log-hash">{entry.current_hash.slice(0, 10)}</span>
          </div>
        ))}
        {run.ledger.total_entries > 10 && (
          <div className="wk-line wk-log-more">
            + {run.ledger.total_entries - 10} more entries in this case
          </div>
        )}
      </div>
      <button type="button" className="wk-button ghost" onClick={onTamper}>
        Try changing the logbook
      </button>
      {tamper && (
        <div className="wk-tamper">
          <p><b>Before:</b> {tamper.before}</p>
          <p><b>After one entry was edited:</b> {tamper.after}</p>
          <p className="wk-line">
            It does not only notice that something changed — it points at the exact
            entry. That is what lets an investigation be re-checked months later.
          </p>
        </div>
      )}
    </div>
  );
}
