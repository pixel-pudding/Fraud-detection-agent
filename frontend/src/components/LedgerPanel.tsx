import { useState } from "react";

import { api, type DemoRun, type TamperResult } from "../api";

export function LedgerPanel({ run, faultRate }: { run: DemoRun; faultRate: number }) {
  const [tamper, setTamper] = useState<TamperResult | null>(null);
  const [busy, setBusy] = useState(false);

  async function onTamper() {
    setBusy(true);
    try {
      setTamper(await api.tamper(run.case_id, faultRate));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="pvfic-card pvfic-panel">
      <header className="pvfic-panel-head">
        <h2 className="pvfic-panel-title">
          <span className="pvfic-step">4</span> The audit trail
        </h2>
        <p className="pvfic-panel-note">
          Every step above is appended to a hash-chained ledger: {run.ledger.total_entries}{" "}
          entries for this case. Each entry binds the hash of what it records to the hash of
          the entry before it.
        </p>
      </header>

      <div className="pvfic-ledger">
        {run.ledger.entries.slice(0, 14).map((entry) => (
          <div className="pvfic-ledger-row" key={entry.sequence_number}>
            <span className="pvfic-ledger-seq">{entry.sequence_number}</span>
            <span className="pvfic-ledger-actor">{entry.actor}</span>
            <span className="pvfic-ledger-op">{entry.operation}</span>
            <span className="pvfic-mono pvfic-ledger-hash">
              {entry.current_hash.slice(0, 12)}
            </span>
          </div>
        ))}
        {run.ledger.total_entries > 14 && (
          <div className="pvfic-ledger-more">
            + {run.ledger.total_entries - 14} more entries
          </div>
        )}
      </div>

      <button type="button" className="pvfic-button pvfic-button--ghost"
              onClick={onTamper} disabled={busy}>
        {busy ? "Editing a past entry…" : "Tamper with the audit trail"}
      </button>

      {tamper && (
        <div className="pvfic-tamper">
          <p>
            <span className="pvfic-chip pvfic-chip--verified">before</span>{" "}
            {tamper.before.message}
          </p>
          <p>
            <span className="pvfic-chip pvfic-chip--refuted">after</span>{" "}
            {tamper.after.message}
          </p>
          <p className="pvfic-panel-note">
            One entry was edited on a copy of the ledger. The chain does not merely report
            that something changed — it names entry {tamper.edited_entry}, which recorded{" "}
            <code>{tamper.edited_operation}</code>. The real ledger is untouched.
          </p>
        </div>
      )}
    </section>
  );
}
