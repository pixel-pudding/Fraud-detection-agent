import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { api, type CaseSummary, type DemoRun, type TamperResult } from "../api";
import {
  BankStep, ClaimsStep, LogStep, ReadStep, ReportStep, STEPS, stepItemCount,
} from "./steps";

const TICK_MS = 520;
const RATES = [
  { v: 0.0, label: "works properly" },
  { v: 0.2, label: "makes mistakes" },
  { v: 0.4, label: "badly broken" },
];

interface Props {
  cases: CaseSummary[];
  caseId: string;
  faultRate: number;
  onCaseChange: (caseId: string) => void;
  onFaultChange: (rate: number) => void;
}

export function Walkthrough({ cases, caseId, faultRate, onCaseChange, onFaultChange }: Props) {
  const [run, setRun] = useState<DemoRun | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [step, setStep] = useState(0);
  const [shown, setShown] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [tamper, setTamper] = useState<TamperResult | null>(null);
  const loadId = useRef(0);

  useEffect(() => {
    const token = ++loadId.current;
    setRun(null); setError(null); setStep(0); setShown(0); setPlaying(false); setTamper(null);
    api.run(caseId, faultRate)
      .then((payload) => { if (token === loadId.current) setRun(payload); })
      .catch((err: Error) => { if (token === loadId.current) setError(err.message); });
  }, [caseId, faultRate]);

  const total = useMemo(
    () => (run ? stepItemCount(STEPS[step].key, run) : 0), [run, step]);

  // Outside playback every step shows its content in full: a visitor who clicks
  // straight to step four should see step four, not an empty stage waiting for
  // a timer. Play is what rewinds a step and reveals it piece by piece.
  useEffect(() => {
    if (!playing && run) setShown(stepItemCount(STEPS[step].key, run));
  }, [playing, run, step]);

  // One timer drives the whole walkthrough: reveal the items of this step, then
  // move to the next. It stops on the last step rather than looping, so the
  // final screen stays up while the room asks questions.
  useEffect(() => {
    if (!playing || !run) return undefined;
    const timer = window.setInterval(() => {
      setShown((current) => {
        if (current < total) return current + 1;
        setStep((currentStep) => {
          if (currentStep >= STEPS.length - 1) { setPlaying(false); return currentStep; }
          return currentStep + 1;
        });
        return 0;
      });
    }, TICK_MS);
    return () => window.clearInterval(timer);
  }, [playing, run, total]);

  const goTo = useCallback((index: number) => {
    setStep(index);
    setShown(run ? stepItemCount(STEPS[index].key, run) : 0);
    setPlaying(false);
  }, [run]);

  const onTamper = useCallback(async () => {
    try {
      setTamper(await api.tamper(caseId, faultRate));
    } catch { /* the button simply does nothing if the run was not recorded */ }
  }, [caseId, faultRate]);

  if (error) {
    return <section className="pvfic-card wk"><p className="wk-line">Could not load a run: {error}</p></section>;
  }
  if (!run) {
    return <section className="pvfic-card wk"><p className="wk-line">Loading the case…</p></section>;
  }

  const current = STEPS[step];
  const selected = cases.find((item) => item.case_id === caseId);

  return (
    <section className="wk">
      <div className="pvfic-card wk-setup">
        <div>
          <label className="wk-label" htmlFor="wk-case">Account under review</label>
          <select id="wk-case" className="wk-select" value={caseId}
                  onChange={(event) => onCaseChange(event.target.value)}>
            {cases.map((item) => (
              <option key={item.case_id} value={item.case_id}>
                {item.case_id} · {item.gold_typology === "benign"
                  ? "nothing wrong with this one" : item.gold_typology?.replace(/_/g, " ")}
              </option>
            ))}
          </select>
          {selected && (
            <p className="wk-hint">
              What really happened here is known, and the system is never allowed to see it.
            </p>
          )}
        </div>
        <div>
          <label className="wk-label">The AI today</label>
          <div className="wk-stops">
            {RATES.map((item) => (
              <button key={item.v} type="button"
                      className={`wk-stop${item.v === faultRate ? " on" : ""}`}
                      onClick={() => onFaultChange(item.v)}>
                {item.label}
              </button>
            ))}
          </div>
          <p className="wk-hint">
            We spoil this share of what the AI says on purpose, so you can watch the
            checker catch it.
          </p>
        </div>
      </div>

      <ol className="wk-rail">
        {STEPS.map((item, index) => (
          <li key={item.key}>
            <button type="button"
                    className={`wk-rail-step${index === step ? " on" : ""}` +
                               `${index < step ? " done" : ""}`}
                    onClick={() => goTo(index)}>
              <span className="wk-rail-num">{index + 1}</span>
              <span className="wk-rail-title">{item.title}</span>
            </button>
          </li>
        ))}
      </ol>

      <div className="pvfic-card wk-stage">
        <h2 className="wk-stage-title">{current.title}</h2>
        <p className="wk-stage-caption">{current.caption}</p>

        {current.key === "bank" && <BankStep run={run} shown={shown} />}
        {current.key === "read" && <ReadStep run={run} shown={shown} />}
        {current.key === "claims" && <ClaimsStep run={run} shown={shown} checked={false} />}
        {current.key === "check" && <ClaimsStep run={run} shown={shown} checked />}
        {current.key === "report" && <ReportStep run={run} shown={shown} />}
        {current.key === "log" && (
          <LogStep run={run} shown={shown} onTamper={onTamper}
                   tamper={tamper && { before: tamper.before.message,
                                       after: tamper.after.message,
                                       entry: tamper.edited_entry }} />
        )}

        {current.key === "report" && (
          <div className="wk-verdict-bar">
            <span className="wk-big">{run.violations.length}</span>
            <span>statements published that the checker had not confirmed</span>
          </div>
        )}
      </div>

      <div className="pvfic-card wk-controls">
        <button type="button" className="wk-button ghost"
                onClick={() => goTo(Math.max(step - 1, 0))} disabled={step === 0}>
          Back
        </button>
        <button type="button" className="wk-button"
                onClick={() => {
                  if (playing) { setPlaying(false); return; }
                  if (step === STEPS.length - 1 && shown >= total) setStep(0);
                  setShown(0);
                  setPlaying(true);
                }}>
          {playing ? "Pause" : (step === STEPS.length - 1 && shown >= total ? "Play again" : "Play")}
        </button>
        <button type="button" className="wk-button ghost"
                onClick={() => goTo(Math.min(step + 1, STEPS.length - 1))}
                disabled={step === STEPS.length - 1}>
          Next
        </button>
        <span className="wk-progress">Step {step + 1} of {STEPS.length}</span>
      </div>
    </section>
  );
}
