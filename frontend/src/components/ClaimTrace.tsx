import { formatValue, type TraceRow } from "../api";

const VERDICT_CLASS: Record<string, string> = {
  VERIFIED: "verified",
  REFUTED: "refuted",
  UNSUPPORTED: "unsupported",
  DISPUTED: "disputed",
};

function statusOf(row: TraceRow): { label: string; tone: string; why: string } {
  if (row.verdict !== "VERIFIED") {
    return {
      label: row.verdict ?? "UNVERIFIED",
      tone: VERDICT_CLASS[row.verdict ?? ""] ?? "unsupported",
      why: row.explanation,
    };
  }
  if (row.citation_ok === false) {
    return { label: "MISCITED", tone: "refuted", why: row.citation_reason };
  }
  return { label: "VERIFIED", tone: "verified", why: "" };
}

export function ClaimTrace({ rows }: { rows: TraceRow[] }) {
  return (
    <section className="pvfic-card pvfic-panel">
      <header className="pvfic-panel-head">
        <h2 className="pvfic-panel-title">
          <span className="pvfic-step">1</span> What the agents claimed
        </h2>
        <p className="pvfic-panel-note">
          Agents never write sentences. Each row is one claim: what it asserts, what the
          verifier recomputed from the records, and whether the two agree.
        </p>
      </header>

      <div className="pvfic-table-wrap">
        <table className="pvfic-table">
          <thead>
            <tr>
              <th>Claim</th>
              <th>Asserted</th>
              <th>Recomputed</th>
              <th>Verdict</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => {
              const status = statusOf(row);
              return (
                <tr key={row.claim_id} className={row.published ? "" : "is-blocked"}>
                  <td>
                    <div className="pvfic-claim-id">{row.claim_id}</div>
                    <div className="pvfic-claim-predicate">{row.predicate}</div>
                    <div className="pvfic-claim-agent">
                      {row.claim_type.toLowerCase()} · {row.source_agent}
                    </div>
                  </td>
                  <td className="pvfic-mono">
                    {formatValue(row.asserted_value, row.predicate)}
                  </td>
                  <td className="pvfic-mono">
                    {formatValue(row.observed_value, row.predicate)}
                  </td>
                  <td>
                    <span className={`pvfic-chip pvfic-chip--${status.tone}`}>
                      {status.label}
                    </span>
                    {status.why && <div className="pvfic-why">{status.why}</div>}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </section>
  );
}
