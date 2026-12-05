import type { CaseSummary } from "../api";

const FAULT_STOPS = [
  { value: 0.0, label: "0%", caption: "Right now: a careful model that makes none." },
  { value: 0.1, label: "10%", caption: "Right now: an ordinary model." },
  { value: 0.2, label: "20%", caption: "Right now: a careless model." },
  { value: 0.4, label: "40%", caption: "Right now: a badly broken model." },
];

interface Props {
  cases: CaseSummary[];
  caseId: string;
  faultRate: number;
  busy: boolean;
  onCaseChange: (caseId: string) => void;
  onFaultChange: (rate: number) => void;
  onRun: () => void;
}

export function Controls({
  cases, caseId, faultRate, busy, onCaseChange, onFaultChange, onRun,
}: Props) {
  const selected = cases.find((c) => c.case_id === caseId);
  const stop = FAULT_STOPS.find((s) => s.value === faultRate) ?? FAULT_STOPS[0];

  return (
    <section className="pvfic-card pvfic-controls">
      <div className="pvfic-control">
        <label className="pvfic-label" htmlFor="case-select">Case</label>
        <select
          id="case-select"
          className="pvfic-select"
          value={caseId}
          onChange={(event) => onCaseChange(event.target.value)}
          disabled={busy}
        >
          {cases.map((item) => (
            <option key={item.case_id} value={item.case_id}>
              {item.case_id} · {item.gold_typology ?? "unlabelled"}
            </option>
          ))}
        </select>
        {selected && (
          <p className="pvfic-hint">
            Subject account <code>{selected.subject_account_id}</code>. The answer key says
            this case is <strong>{selected.gold_is_fraud ? selected.gold_typology : "benign"}</strong>,
            and nothing in the pipeline is allowed to read it.
          </p>
        )}
      </div>

      <div className="pvfic-control">
        <label className="pvfic-label" htmlFor="fault-slider">
          How often the model makes a mistake
        </label>
        <div className="pvfic-stops">
          {FAULT_STOPS.map((item) => (
            <button
              key={item.value}
              type="button"
              className={`pvfic-stop ${item.value === faultRate ? "is-active" : ""}`}
              onClick={() => onFaultChange(item.value)}
              disabled={busy}
            >
              {item.label}
            </button>
          ))}
        </div>
        <p className="pvfic-hint">
          We deliberately corrupt this share of the model's claims — wrong numbers, invented
          record IDs, patterns that are not there. {stop.caption}
        </p>
      </div>

      <div className="pvfic-control pvfic-control--action">
        <button type="button" className="pvfic-button" onClick={onRun} disabled={busy}>
          {busy ? "Investigating…" : "Run the investigation"}
        </button>
      </div>
    </section>
  );
}
