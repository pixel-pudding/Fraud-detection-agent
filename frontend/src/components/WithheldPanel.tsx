import type { WithheldClaim } from "../api";

/** What the model tried to say, and why the system refused it.

The most persuasive panel in the demo, so it gets the full width and a real
table: a reason squeezed into a narrow column is a reason nobody reads. */
export function WithheldPanel({ withheld }: { withheld: WithheldClaim[] }) {
  return (
    <section className="pvfic-card pvfic-panel">
      <header className="pvfic-panel-head">
        <h2 className="pvfic-panel-title">
          <span className="pvfic-step">3</span> Evidence withheld · {withheld.length}
        </h2>
        <p className="pvfic-panel-note">
          Every claim the system refused, with the verifier's reason. A pipeline without
          this gate would have printed all of it as fact, and a reader could not have told
          which sentences were sound.
        </p>
      </header>

      {withheld.length === 0 ? (
        <p className="pvfic-empty">
          Nothing was refused in this run — raise the error rate to see the gate work.
        </p>
      ) : (
        <div className="pvfic-table-wrap pvfic-table-wrap--short">
          <table className="pvfic-table">
            <thead>
              <tr>
                <th>Status</th>
                <th>Claim</th>
                <th>Why it was refused</th>
              </tr>
            </thead>
            <tbody>
              {withheld.map((item) => (
                <tr key={item.claim_id}>
                  <td>
                    <span className={`pvfic-chip pvfic-chip--${
                      item.status === "DISPUTED" ? "disputed" : "refuted"}`}>
                      {item.status}
                    </span>
                  </td>
                  <td>
                    <div className="pvfic-claim-id">{item.claim_id}</div>
                    <div className="pvfic-claim-agent">
                      {item.claim_type.toLowerCase()} · {item.source_agent}
                    </div>
                  </td>
                  <td className="pvfic-reason">{item.reason}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
