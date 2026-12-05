import { useCallback, useEffect, useState } from "react";

import { api, type CaseSummary, type DemoRun } from "./api";
import { CaseFile } from "./components/CaseFile";
import { ClaimTrace } from "./components/ClaimTrace";
import { Controls } from "./components/Controls";
import { LedgerPanel } from "./components/LedgerPanel";
import { WithheldPanel } from "./components/WithheldPanel";
import { StatRow } from "./components/StatRow";

interface HealthStatus {
  status: string;
  version: string;
  llm_mode: string;
}

const PIPELINE = [
  "read the records",
  "state typed claims",
  "recompute every claim",
  "check the citations",
  "compile the report",
  "audit the result",
];

export default function App() {
  const [health, setHealth] = useState<HealthStatus | null>(null);
  const [cases, setCases] = useState<CaseSummary[]>([]);
  const [caseId, setCaseId] = useState("");
  const [faultRate, setFaultRate] = useState(0.2);
  const [run, setRun] = useState<DemoRun | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    fetch("/api/health")
      .then((response) => response.json())
      .then(setHealth)
      .catch(() => setHealth(null));
    api.cases()
      .then((payload) => {
        setCases(payload.cases);
        if (payload.cases.length > 0) setCaseId(payload.cases[0].case_id);
      })
      .catch((err: Error) => setError(err.message));
  }, []);

  const investigate = useCallback(async () => {
    if (!caseId) return;
    setBusy(true);
    setError(null);
    try {
      setRun(await api.run(caseId, faultRate));
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }, [caseId, faultRate]);

  return (
    <div className="pvfic-shell">
      <header className="pvfic-header">
        <div className="pvfic-brand">
          <div className="pvfic-brand-mark">PV</div>
          <div>
            <h1 className="pvfic-title">
              Provenance-Verified Fraud Investigation Copilot
            </h1>
            <p className="pvfic-subtitle">
              An AI investigator that cannot state a number it has not proved
            </p>
          </div>
        </div>
        <span className={`pvfic-pill ${health ? "pvfic-pill--sage" : "pvfic-pill--amber"}`}>
          {health
            ? `Backend ready · v${health.version} · model: ${health.llm_mode}`
            : "Backend unreachable — start uvicorn on port 8000"}
        </span>
      </header>

      <main className="pvfic-main">
        <section className="pvfic-card pvfic-intro">
          <h2 className="pvfic-intro-title">What this demonstrates</h2>
          <p>
            An AI writing a fraud report can produce a fluent sentence with a wrong number,
            and nobody can tell by reading it. Here the agents are not allowed to write
            sentences at all. They emit <strong>claims</strong>; plain code recomputes every
            claim against the bank records; and the report is assembled only from what
            survived.
          </p>
          <p className="pvfic-intro-ask">
            Turn the error rate up and watch the left column fill with rejected claims while
            the right column stays clean.
          </p>
          <ol className="pvfic-pipeline">
            {PIPELINE.map((step, index) => (
              <li key={step}>
                <span className="pvfic-pipeline-index">{index + 1}</span>
                {step}
              </li>
            ))}
          </ol>
        </section>

        <Controls
          cases={cases}
          caseId={caseId}
          faultRate={faultRate}
          busy={busy}
          onCaseChange={setCaseId}
          onFaultChange={setFaultRate}
          onRun={investigate}
        />

        {error && <div className="pvfic-card pvfic-error">Could not reach the backend: {error}</div>}

        {!run && !error && (
          <div className="pvfic-card pvfic-empty-state">
            Pick a case and press <strong>Run the investigation</strong>.
          </div>
        )}

        {run && (
          <>
            <StatRow stats={run.stats} violations={run.violations.length} />
            <div className="pvfic-split">
              <ClaimTrace rows={run.trace} />
              <CaseFile run={run} />
            </div>
            <WithheldPanel withheld={run.report.withheld} />
            <LedgerPanel run={run} />
            <p className="pvfic-footnote">
              Case {run.case_id} · subject {run.subject_account_id} ·{" "}
              {run.stats.evidence_calls} evidence reads ·{" "}
              {run.stats.faults_blocked}/{run.stats.faults_injected} injected errors blocked ·
              investigated in {run.stats.seconds}s
            </p>
          </>
        )}
      </main>
    </div>
  );
}
