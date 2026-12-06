import { useCallback, useEffect, useState } from "react";

import { api, type CaseSummary, type DemoRun } from "./api";
import { CaseFile } from "./components/CaseFile";
import { ClaimTrace } from "./components/ClaimTrace";
import { Controls } from "./components/Controls";
import { LedgerPanel } from "./components/LedgerPanel";
import { StatRow } from "./components/StatRow";
import { Walkthrough } from "./components/Walkthrough";
import { WithheldPanel } from "./components/WithheldPanel";

type Mode = "walkthrough" | "technical";

export default function App() {
  const [mode, setMode] = useState<Mode>("walkthrough");
  const [cases, setCases] = useState<CaseSummary[]>([]);
  const [caseId, setCaseId] = useState("");
  const [faultRate, setFaultRate] = useState(0.2);
  const [recorded, setRecorded] = useState(false);
  const [run, setRun] = useState<DemoRun | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api.cases()
      .then(async (payload) => {
        setCases(payload.cases);
        if (payload.cases.length > 0) setCaseId(payload.cases[0].case_id);
        const live = await fetch("/api/health").then((r) => r.ok).catch(() => false);
        setRecorded(!live);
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
            <h1 className="pvfic-title">Provenance-Verified Fraud Investigation Copilot</h1>
            <p className="pvfic-subtitle">
              An AI investigator that cannot state a number it has not proved
            </p>
          </div>
        </div>
        <div className="pvfic-header-right">
          <div className="wk-modes">
            <button type="button" className={`wk-mode${mode === "walkthrough" ? " on" : ""}`}
                    onClick={() => setMode("walkthrough")}>Walkthrough</button>
            <button type="button" className={`wk-mode${mode === "technical" ? " on" : ""}`}
                    onClick={() => setMode("technical")}>Technical view</button>
          </div>
          <span className={`pvfic-pill ${recorded ? "pvfic-pill--amber" : "pvfic-pill--sage"}`}>
            {recorded ? "replaying recorded runs" : "live backend"}
          </span>
        </div>
      </header>

      <main className="pvfic-main">
        {error && cases.length === 0 && (
          <div className="pvfic-card pvfic-error">Could not load any cases: {error}</div>
        )}

        {mode === "walkthrough" && cases.length > 0 && (
          <Walkthrough cases={cases} caseId={caseId} faultRate={faultRate}
                       onCaseChange={setCaseId} onFaultChange={setFaultRate} />
        )}

        {mode === "technical" && (
          <>
            <Controls cases={cases} caseId={caseId} faultRate={faultRate} busy={busy}
                      onCaseChange={setCaseId} onFaultChange={setFaultRate} onRun={investigate} />
            {error && <div className="pvfic-card pvfic-error">{error}</div>}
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
                <LedgerPanel run={run} faultRate={faultRate} />
                <p className="pvfic-footnote">
                  Case {run.case_id} · subject {run.subject_account_id} ·{" "}
                  {run.stats.evidence_calls} evidence reads ·{" "}
                  {run.stats.faults_blocked}/{run.stats.faults_injected} injected errors blocked ·
                  investigated in {run.stats.seconds}s
                </p>
              </>
            )}
          </>
        )}
      </main>
    </div>
  );
}
