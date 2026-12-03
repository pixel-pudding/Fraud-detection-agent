"""PVFIC command line.

    python -m pvfic gen --cases 60          build the synthetic snapshot
    python -m pvfic run case_0001           investigate one case
    python -m pvfic run case_0002 --faults 0.4
    python -m pvfic bench --limit 20        five-arm benchmark
    python -m pvfic sweep                   fault-rate sweep -> RESULTS.md
    python -m pvfic ledger case_0001 --tamper
    python -m pvfic demo                    scripted review walkthrough
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from pvfic.agents.backends import MockBackend, build as build_backend
from pvfic.eval import benchmark, sweep as sweep_mod
from pvfic.eval.faults import DEFAULT_RATES
from pvfic.ledger.ledger import ProvenanceLedger, validate_chain
from pvfic.pipeline import list_cases, run_case

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SNAPSHOT = REPO_ROOT / "data" / "snapshots" / "pvfic_snapshot.duckdb"
LEDGER_DIR = REPO_ROOT / "data" / "ledgers"
RULE = "─" * 78


def _backend(spec: str, faults: float, seed: int):
    if spec == "mock":
        return MockBackend(seed=seed,
                           faults={f: faults for f in DEFAULT_RATES} if faults else {})
    return build_backend(spec)


def cmd_gen(args) -> None:
    sys.path.insert(0, str(REPO_ROOT / "scripts"))
    from pvfic.bench.generator import generate_dataset
    from pvfic.bench.storage import build_duckdb_snapshot, validate_duckdb_snapshot

    data_dir = REPO_ROOT / "data"
    bundles, manifest = generate_dataset(
        total_cases=args.cases, master_seed=args.seed,
        cases_dir=data_dir / "cases", processed_dir=data_dir / "processed",
    )
    build_duckdb_snapshot(bundles, snapshot_path=DEFAULT_SNAPSHOT)
    print(json.dumps(validate_duckdb_snapshot(DEFAULT_SNAPSHOT), indent=2, default=str))


def cmd_run(args) -> None:
    LEDGER_DIR.mkdir(parents=True, exist_ok=True)
    ledger_path = Path(args.ledger) if args.ledger else LEDGER_DIR / f"{args.case}.jsonl"
    ledger_path.unlink(missing_ok=True)
    run = run_case(args.snapshot, args.case, _backend(args.backend, args.faults, args.seed),
                   budget=args.budget, repair_rounds=args.repair, ledger_path=ledger_path)
    print(run.report.as_text())
    print()
    keep = ("claims", "deduplicated", "findings", "assessment", "withheld",
            "contradictions", "violations", "faults_injected", "faults_blocked",
            "citation_failures", "evidence_calls", "ledger_entries", "backend", "seconds")
    print("run    ", json.dumps({k: run.stats[k] for k in keep}))
    print("repair ", json.dumps(run.stats["repair"]))
    print("ledger ", ledger_path)
    if args.json:
        Path(args.json).write_text(json.dumps({
            "report": run.report.to_dict(),
            "claims": [c.model_dump(mode="json") for c in run.claims],
            "results": {k: v.model_dump(mode="json") for k, v in run.results.items()},
            "citations": {k: v.to_dict() for k, v in run.checks.items()},
            "stats": run.stats,
        }, indent=2, default=str))
        print("json   ", args.json)


def cmd_bench(args) -> None:
    result = benchmark.run(args.snapshot, fault_rate=args.faults, limit=args.limit,
                           split=args.split, backend_spec=args.backend,
                           budget=args.budget, out_json=args.json)
    print(f"{result['cases']} cases | backend {result['backend']} | "
          f"model fault rate {result['fault_rate']}")
    print(RULE)
    print(benchmark.table(result))
    print(RULE)
    print("typology confirmation against gold labels")
    for arm, metrics in result["typology_detection"].items():
        print(f"  {arm:20s} P={metrics['precision']} R={metrics['recall']} "
              f"F1={metrics['f1']}")
    print()
    print("model faults blocked by family, verifier arm")
    for family, metrics in result["faults_by_family"]["A3_verifier"].items():
        print(f"  {family:24s} injected {metrics['injected']:4d}   "
              f"blocked {metrics['blocked_%']}%")
    print()
    print(f"repair                        {result['repair']}")
    print(f"contradictions disclosed      {result['contradictions_disclosed']}")
    print(f"invariant violations          {result['invariant_violations']}")
    print(f"cost  {result['cost']['evidence_calls']} evidence calls, "
          f"{result['cost']['seconds_per_case']}s per case")
    if args.json:
        print(f"json  {args.json}")


def cmd_sweep(args) -> None:
    out = sweep_mod.run(args.snapshot, limit=args.limit,
                        results_md=REPO_ROOT / "RESULTS.md")
    print(json.dumps(out, indent=2))


def tamper_test(ledger_path: Path) -> dict:
    """Edit one past entry and show that the chain localises the edit."""
    ledger = ProvenanceLedger.load(ledger_path)
    before = validate_chain(ledger_path)
    lines = ledger_path.read_text(encoding="utf-8").splitlines()
    if len(lines) < 3:
        return {"skipped": "ledger too short"}
    index = len(lines) // 2
    entry = json.loads(lines[index])
    entry["extra_data"] = {**(entry.get("extra_data") or {}), "tampered": True}
    lines[index] = json.dumps(entry)
    corrupted = ledger_path.with_suffix(".tampered.jsonl")
    corrupted.write_text("\n".join(lines) + "\n", encoding="utf-8")
    after = validate_chain(corrupted)
    return {
        "entries": len(ledger.entries),
        "before": {"valid": before.valid, "message": before.message},
        "after": {"valid": after.valid, "message": after.message},
        "edited_entry": entry.get("sequence_number"),
        "edited_operation": entry.get("operation"),
        "tampered_file": str(corrupted),
    }


def cmd_ledger(args) -> None:
    path = Path(args.ledger) if args.ledger else LEDGER_DIR / f"{args.case}.jsonl"
    if not path.exists():
        sys.exit(f"{path} not found - run `python -m pvfic run {args.case}` first")
    if args.tamper:
        print(json.dumps(tamper_test(path), indent=2))
        return
    ledger = ProvenanceLedger.load(path)
    result = validate_chain(path)
    print(f"{len(ledger.entries)} entries | valid={result.valid} | {result.message}")
    for entry in ledger.entries[:args.show]:
        print(f"  {entry.sequence_number:3d} {entry.actor:22s} {entry.operation:24s} "
              f"{entry.current_hash[:12]}")


def cmd_demo(args) -> None:
    cases = list_cases(args.snapshot, limit=4)
    if not cases:
        sys.exit("no cases - run `python -m pvfic gen` first")
    honest, careless = cases[0]["case_id"], cases[1]["case_id"]

    def header(step: int, title: str) -> None:
        print(f"\n{RULE}\n  STEP {step}  {title}\n{RULE}")

    LEDGER_DIR.mkdir(parents=True, exist_ok=True)
    header(1, "A clean run: what the system publishes")
    run = run_case(args.snapshot, honest, MockBackend())
    print(run.report.as_text())

    header(2, "The same system with a careless model (40% fault rate)")
    ledger_path = LEDGER_DIR / f"demo_{careless}.jsonl"
    ledger_path.unlink(missing_ok=True)
    run2 = run_case(args.snapshot, careless,
                    MockBackend(seed=11, faults={f: 0.4 for f in DEFAULT_RATES}),
                    ledger_path=ledger_path)
    print(run2.report.as_text())
    print(f"\n  {run2.stats['faults_blocked']}/{run2.stats['faults_injected']} planted "
          f"errors blocked; {run2.stats['violations']} unverified statements in the file.")

    header(3, "Tamper the audit trail and watch the chain localise it")
    print(json.dumps(tamper_test(ledger_path), indent=2))

    header(4, "Benchmark: the gate is the only variable")
    result = benchmark.run(args.snapshot, fault_rate=0.2, limit=args.limit or 20)
    print(benchmark.table(result))
    print(f"\n  invariant violations: {result['invariant_violations']}")
    print(f"  typology F1: no verifier "
          f"{result['typology_detection']['A1_no_verifier']['f1']}, verifier "
          f"{result['typology_detection']['A3_verifier']['f1']}, verifier+repair "
          f"{result['typology_detection']['A4_verifier_repair']['f1']}")


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(
        prog="pvfic", description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--snapshot", default=str(DEFAULT_SNAPSHOT))
    sub = parser.add_subparsers(dest="command", required=True)

    gen = sub.add_parser("gen", help="generate the synthetic dataset and snapshot")
    gen.add_argument("--cases", type=int, default=250)
    gen.add_argument("--seed", type=int, default=42)
    gen.set_defaults(func=cmd_gen)

    run = sub.add_parser("run", help="investigate one case")
    run.add_argument("case")
    run.add_argument("--faults", type=float, default=0.0,
                     help="per-family model fault rate, 0 to 1")
    run.add_argument("--backend", default="mock",
                     help="mock | anthropic[:model] | openai[:model] | gemini[:model] | ollama[:model]")
    run.add_argument("--budget", type=float, default=7.0)
    run.add_argument("--repair", type=int, default=1)
    run.add_argument("--seed", type=int, default=3)
    run.add_argument("--ledger", default=None)
    run.add_argument("--json", default=None)
    run.set_defaults(func=cmd_run)

    bench = sub.add_parser("bench", help="five-arm benchmark")
    bench.add_argument("--faults", type=float, default=0.2)
    bench.add_argument("--limit", type=int, default=None)
    bench.add_argument("--split", default=None)
    bench.add_argument("--backend", default="mock")
    bench.add_argument("--budget", type=float, default=7.0)
    bench.add_argument("--json", default="reports/evaluation/bench.json")
    bench.set_defaults(func=cmd_bench)

    sweep = sub.add_parser("sweep", help="fault-rate sweep, writes RESULTS.md")
    sweep.add_argument("--limit", type=int, default=None)
    sweep.set_defaults(func=cmd_sweep)

    ledger = sub.add_parser("ledger", help="validate or tamper with a case ledger")
    ledger.add_argument("case")
    ledger.add_argument("--ledger", default=None)
    ledger.add_argument("--tamper", action="store_true")
    ledger.add_argument("--show", type=int, default=10)
    ledger.set_defaults(func=cmd_ledger)

    demo = sub.add_parser("demo", help="scripted walkthrough for a review")
    demo.add_argument("--limit", type=int, default=20)
    demo.set_defaults(func=cmd_demo)

    args = parser.parse_args(argv)
    args.func(args)
