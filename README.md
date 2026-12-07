# Provenance-Verified Fraud Investigation Copilot (PVFIC)

An academic research prototype for financial fraud investigation built around **verification-first report compilation**:

```text
INVESTIGATE -> GENERATE STRUCTURED CLAIMS -> VERIFY -> CITE -> REPAIR -> GATE -> COMPILE -> AUDIT
```

Agents are not allowed to write sentences. They emit typed **claims**; a deterministic verifier re-executes every claim against the DuckDB snapshot; a citation gate checks that the rows a claim cites are the rows its value actually rests on; and the report compiler writes each line from the claim's parameters and the verifier's own recomputed value. The language model never verifies its own factual claims, and never phrases a fact.

At a 20% model error rate an unverified pipeline publishes a large share of statements that do not hold up. This one publishes none — see [RESULTS.md](RESULTS.md).

## Live demo

| | |
|---|---|
| **[pvfic.vercel.app](https://pvfic.vercel.app)** | ABC Bank explainer — one case told end to end for a non-technical audience. |
| **[pvfic.vercel.app/dashboard](https://pvfic.vercel.app/dashboard)** | The investigation dashboard. Pick a case, set how often the model is made to lie, and watch the verifier catch it. |

Both are static: the hosted dashboard replays runs recorded from the real
pipeline (`web/dashboard/runs.json`), so it needs no backend. Point it at a
running API instead by following [Quick start](#quick-start). See
[`web/README.md`](web/README.md) for how the site is built and redeployed.

> **Research disclaimer:** PVFIC is an academic investigation-support prototype operating strictly on synthetic financial data. It does not process real banking records and never claims to determine real-world criminal guilt.

## Architecture

- **Stage A — ACQUIRE (`pvfic.bench`, `pvfic.evidence`)**: synthetic case bundles loaded into DuckDB (`transactions`, `accounts`, `devices`, `kyc`, `complaints`, `sessions`), reached only through the typed, logged, replayable Evidence API (`account`, `get_txn`, `txns`, `agg`, `neighbors`, `motif_match`, `device_link`, `complaint_search`, `kyc`). Every read is recorded, so a claim can cite the call that produced it.
- **Stage B — CLAIM (`pvfic.claims`, `pvfic.agents`)**: frozen Pydantic v2 schemas for six claim types (`LOOKUP`, `AGGREGATE`, `MOTIF`, `TEMPORAL`, `LINK`, `INFER`), five investigation agents (profile, timeline, typology, graph risk, cross-source), a step-budgeted planner, and claim de-duplication that preserves genuine disagreement for the contradiction engine.
- **Stage C — VERIFY (`pvfic.verify`, `pvfic.ledger`)**: a pure deterministic verifier with no model imports, producing `VERIFIED`, `REFUTED`, `UNSUPPORTED` or `DISPUTED`; a separate **citation gate** (`pvfic.verify.citations`); a cross-source contradiction engine; a **verifier-guided repair round** (`pvfic.verify.repair`); and a SHA-256 hash-chained provenance ledger that localises any later edit to a numbered entry.
- **Stage D — COMPILE (`pvfic.compile`)**: a report compiler that renders from specification plus recomputed value, and an independent auditor enforcing the **Report Integrity Invariant** (I1–I5) over the finished text.
- **Graph & GNN (`pvfic.graph`)**: NetworkX + PyTorch Geometric multigraph representation with ego IDs, port numbering and reverse message passing, plus a Graph Evidence Bridge that turns important subgraphs into candidate `MOTIF` / `LINK` claims. PyTorch is optional; everything else runs without it.
- **Evaluation (`pvfic.eval`)**: five model-fault families (F1–F5), a five-arm benchmark scored on an identical claim set, and a fault-rate sweep.

### The Report Integrity Invariant

Checked by `pvfic.compile.invariant` on every run, by code that did not write the report:

| | property |
|---|---|
| I1 | every rendered line cites a claim the verifier marked `VERIFIED` and that passed the citation gate |
| I2 | every number in the body was emitted from a value the verifier observed, a record ID, a window bound or a record count |
| I3 | every inference rests on at least its required number of verified claims |
| I4 | no withheld claim contributes to the findings |
| I5 | every detected contradiction is disclosed in the file |

I2 is enforced by stripping the tokens the renderer registered and failing on any digit left standing — so a fabricated figure cannot pass even if a future change introduces one.

## Quick start

```bash
pip install -e "./backend[dev]"

python -m pvfic gen --cases 250         # synthetic dataset + DuckDB snapshot
python -m pvfic run case_0001           # investigate one case, print the case file
python -m pvfic run case_0002 --faults 0.4   # the same, with a careless model
python -m pvfic bench --limit 50        # five-arm benchmark
python -m pvfic sweep                   # fault-rate sweep -> RESULTS.md
python -m pvfic ledger case_0001 --tamper    # tamper localisation
python -m pvfic demo                    # scripted review walkthrough

pytest backend/tests backend/pvfic/tests     # 29 tests
```

On Windows PowerShell, prefix with the virtual environment, e.g. `.\.venv\Scripts\python.exe -m pvfic demo`.

### The dashboard

Two terminals:

```bash
# 1. the backend
python -m uvicorn pvfic.api.app:app --reload --host 127.0.0.1 --port 8000

# 2. the dashboard
cd frontend && npm install && npm run dev        # http://localhost:5173
```

The dashboard has two modes, switched in the header.

**Walkthrough** is the default and is built for someone who has never seen the
project: six steps that play through one investigation — the bank, the
specialists reading records, the claims they make, the checker re-doing every
figure, the report being written, and the tamper-evident log. Plain words in
front, the system's own vocabulary kept small beside them. Press *Play* to
watch it run, or click any step to jump.

**Technical view** is the detailed instrument panel. For one case it shows:

1. **What the agents claimed** — every claim, what it asserts, what the verifier
   recomputed from the records, and whether the two agree.
2. **What reached the case file** — the compiled findings and the assessment,
   each sentence written from the verifier's own numbers with its records named.
3. **Evidence withheld** — every claim the system refused, with the reason.
4. **The audit trail** — the hash-chained ledger, and a button that edits one
   past entry on a copy so you can watch the chain name the entry that changed.

Both modes share a *model error rate* control. At 0% the model is careful; at 40%
two claims in five are corrupted on purpose. Turning it up fills the withheld
panel while the findings stay clean and "unverified statements published" stays
at zero — that counter is the whole argument of the project in one number.

| endpoint | what it serves |
|---|---|
| `GET /cases` | case list with gold labels |
| `POST /cases/{case_id}/investigate` | run the pipeline, return the compiled case file |
| `GET /cases/{case_id}/report` | the gated report |
| `GET /cases/{case_id}/trace` | every claim with its verdict and citation check |
| `GET /cases/{case_id}/evidence` | the recorded evidence calls |
| `GET /cases/{case_id}/ledger` | the provenance chain and its validation |

A report is only ever served from a real pipeline run, so the dashboard shows what the verifier passed, never a cached narrative.

### Using a live model

The default backend is deterministic and needs no API key, which is what the benchmark uses. To put a real model in the loop:

```bash
export ANTHROPIC_API_KEY=...
python -m pvfic run case_0001 --backend anthropic:claude-sonnet-4-5

export GEMINI_API_KEY=...
python -m pvfic run case_0001 --backend gemini:gemini-2.5-flash

python -m pvfic run case_0001 --backend ollama:llama3.1   # fully local
```

The verifier, the citation gate, the compiler and the auditor are identical in both cases, so mock and live runs are directly comparable.

## Two kinds of adversarial test

They are deliberately separate, and the distinction matters when reporting results:

| | planted where | tests | defined in |
|---|---|---|---|
| **T1–T5** | in the **records** — a phantom row, an off-by-amount complaint, a date shift | whether an investigation is misled by bad source data | `pvfic.bench.schemas` |
| **F1–F5** | in **what the model says** — value drift, window shift, phantom citation, false motif, ungrounded inference | whether the verifier catches a careless analyst | `pvfic.eval.faults` |

## Honest limits

- With the mock backend, honest claims are computed in `pvfic.evidence.api` and recomputed in `pvfic.verify.verifier`. These are two separately written code paths, so agreement is a real cross-check — but they read the same store, so the measured false-rejection rate is a property of the harness, not a prediction about a live model.
- `A2_self_check` is a **stand-in** for model self-verification, configured to catch only surface problems. It is a baseline shape drawn from the literature, not a measurement of any particular model.
- The data is synthetic because the benchmark needs **gold evidence** — which exact records support a finding — and no public AML dataset ships that. The results characterise the mechanism, not real-world detection rates.
- A grounded inference can still be a bad inference: the verifier guarantees a judgement rests only on verified facts, not that the reasoning from them was sound.

## Phase status

See [DEVELOPMENT_PROGRESS.md](DEVELOPMENT_PROGRESS.md).
