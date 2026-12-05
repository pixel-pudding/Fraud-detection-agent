import type { DemoRun } from "../api";

export function CaseFile({ run }: { run: DemoRun }) {
  const { report } = run;
  return (
    <section className="pvfic-card pvfic-panel pvfic-panel--scroll">
      <header className="pvfic-panel-head">
        <h2 className="pvfic-panel-title">
          <span className="pvfic-step">2</span> What reached the case file
        </h2>
        <p className="pvfic-panel-note">
          Every sentence below was written by the compiler from the verifier's own
          recomputed numbers, with the records it rests on named in brackets.
        </p>
      </header>

      <h3 className="pvfic-section-title">Findings</h3>
      {report.findings.length === 0 && (
        <p className="pvfic-empty">Nothing survived verification in this run.</p>
      )}
      <ol className="pvfic-findings">
        {report.findings.map((line) => (
          <li key={line.claim_id}>
            <span>{line.text}</span>
            <span className="pvfic-origin">from {line.claim_id}</span>
          </li>
        ))}
      </ol>

      <h3 className="pvfic-section-title">Assessment · inference, not fact</h3>
      {report.assessment.length === 0 ? (
        <p className="pvfic-empty">
          Too little was established for a conclusion to be drawn.
        </p>
      ) : (
        <ul className="pvfic-assessment">
          {report.assessment.map((line) => (
            <li key={line.claim_id}>{line.text}</li>
          ))}
        </ul>
      )}

      {report.contradictions.length > 0 && (
        <>
          <h3 className="pvfic-section-title">Disclosed contradictions</h3>
          <ul className="pvfic-contradictions">
            {report.contradictions.map((item, index) => (
              <li key={index}>
                <strong>{item.contradiction_type ?? "contradiction"}</strong>{" "}
                {item.description}
              </li>
            ))}
          </ul>
        </>
      )}

    </section>
  );
}
