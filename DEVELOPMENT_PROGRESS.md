# PVFIC Development Progress

## Current phase: Phases 1–8 complete; Phase 9 in progress

Verified on Linux with Python 3.13: `29 passed, 1 skipped` (the skip is the Phase 3 GNN suite, which needs PyTorch Geometric). Benchmark and sweep reproduce from a single command.

### Module checklist

- [x] **Phase 1** Repository structure, FastAPI health endpoint, Vite React TypeScript shell, documentation
- [x] **Phase 2** Synthetic dataset generator (250 cases: 50 dev, 50 val, 150 test; record traps `T1–T5`; five formal typologies plus benign), frozen case-bundle schema, DuckDB snapshot loader (0 integrity errors), NetworkX graph builder and Cytoscape serializer
- [x] **Phase 3** Graph feature engineering (21 node, 15 edge features, ego IDs, chronological port numbering, reverse message passing), `LogisticGraphBaseline`, PyG `MultigraphFraudGNN` (GINEConv + gated edge readout), Graph Evidence Bridge, 3-seed evaluation
- [x] **Phase 4** Claim schema freeze, six deterministic verifiers, contradiction engine, provenance ledger and offline validation (`validate_chain`)
- [x] **Phase 5** Typed Evidence API (`pvfic.evidence.api`), five investigation agents, step-budgeted planner, model backends (mock / Anthropic / OpenAI-compatible / Gemini / Ollama), claim de-duplication
- [x] **Phase 6** Verification-gated report compiler, citation gate, verifier-guided repair round, Report Integrity Invariant audit (I1–I5)
- [x] **Phase 7** Investigation API (`/cases`, `/investigate`, `/demo`, `/report`, `/trace`, `/evidence`, `/ledger`, `/ledger/tamper`) and the React dashboard: claim trace, compiled case file, withheld evidence, hash-chain viewer with a live tamper demonstration, and a model-error-rate control that makes the gate visible
- [x] **Phase 8** Five model-fault families (`F1–F5`), five-arm benchmark on an identical claim set, fault-rate sweep, tamper experiment, [RESULTS.md](RESULTS.md)
- [~] **Phase 9** End-to-end verification and the demo script are in place (`python -m pvfic demo`); the hand-audit write-up and a live-model run are still to do

### What each stage added beyond the plan

- **A citation gate as a separate check.** The verifier answers "is the value right?"; it does not answer "does this claim cite the rows the value rests on?". A claim can state a correct total while citing unrelated records. `pvfic.verify.citations` compares the cited rows against the rows the verifier touched and is applied after verification, leaving the verifier a pure value check.
- **A repair round.** Rejected claims return once to their agent with the verifier's complaint attached, and face the identical gate. This recovers roughly a quarter of rejected claims and most of the recall that strict rejection costs, without publishing a single unverified statement. Claims rejected as `DISPUTED` are *not* retried: a contradiction in the records is not something a redraft can fix.
- **The Report Integrity Invariant, audited independently.** During development this caught three real bugs in the compiler's own renderers — a derived count, a `:g`-formatted float and a date group that were printed without being registered. A property that catches its author's mistakes is worth more than one that is asserted.

### Deliberate deviations from the original plan

- **No LangGraph.** The planner is a few lines of ordering and a budget (`pvfic.agents.planner`). Keeping it dependency-free means the agent layer runs anywhere the verifier runs, which matters for reproducibility on the examiners' machines.
- **PyTorch is optional.** Nothing outside `pvfic.graph` imports it, and the Phase 3 tests skip cleanly when it is absent, so the whole pipeline installs and runs on a laptop without a 2 GB dependency.
- **The risk agent's score is an inference, never a fact.** Its input features are emitted as verifiable `AGGREGATE` claims and the score enters as an `INFER` claim supported by them. The GNN can be wired behind the same interface without changing the claim contract.
- **Case bundles do not contain claims.** Claims are produced at investigation time by the agents, not baked into the dataset, so the Phase 4 test builds them through the agent layer.

### Environment notes

- Developed on Windows (Python 3.10) and verified on Linux (Python 3.13). Hardcoded `d:/PVFIC/...` paths in the Phase 4 tests were replaced with paths derived from the test file, so the suite runs on any machine and in CI.
- `docker` and `make` are not required; every workflow has a direct `python -m pvfic ...` equivalent.
- FastAPI's `TestClient` needs `socket.socketpair()`, which is blocked in some restricted sandboxes; the Phase 7 tests skip rather than fail when the snapshot is missing.

### Known issues and trade-offs

- The dashboard is a single page by choice. Per-case graph visualisation (Cytoscape is already a dependency) is the obvious next addition.
- `A2_self_check` is a configured stand-in for model self-verification, not a measurement of any model. Replacing it with a live model call is the clearest next experiment.
- No live-model run yet. The backends are implemented and one flag switches them on; the work is running it, reading the failures and reporting them honestly.
- At a 0% model fault rate the unverified arm still shows unsupported statements, because claims can be `DISPUTED` by the dataset's own planted record traps. That is the contradiction engine doing its job on conflicting data, not a model error.
