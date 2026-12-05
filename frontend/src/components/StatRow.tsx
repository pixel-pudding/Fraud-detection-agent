import type { RunStats } from "../api";

interface Props {
  stats: RunStats;
  violations: number;
}

export function StatRow({ stats, violations }: Props) {
  const published = stats.findings + stats.assessment;
  const tiles = [
    { label: "Claims the agents made", value: stats.claims,
      note: "nothing here is prose — each one is a checkable statement" },
    { label: "Reached the case file", value: published,
      note: "recomputed from the records and correctly cited" },
    { label: "Blocked", value: stats.withheld,
      note: "listed with a reason, never silently dropped" },
    { label: "Unverified statements published", value: violations,
      note: "the guarantee: this stays at zero", highlight: true },
  ];

  return (
    <section className="pvfic-stats">
      {tiles.map((tile) => (
        <div
          key={tile.label}
          className={`pvfic-card pvfic-stat ${tile.highlight ? "pvfic-stat--headline" : ""}`}
        >
          <span className="pvfic-stat-value">{tile.value}</span>
          <span className="pvfic-stat-label">{tile.label}</span>
          <span className="pvfic-stat-note">{tile.note}</span>
        </div>
      ))}
    </section>
  );
}
