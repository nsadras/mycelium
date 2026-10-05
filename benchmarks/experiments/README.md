# Model contract experiments

The maintained benchmark CLI is `python -m benchmarks`; see the [benchmark guide](../README.md). These standalone scripts are opt-in experiments, not automatically executed tests.

| Script | Purpose |
| --- | --- |
| `truth_scope_probes.py` | Exercise current owner-independent truth candidate and pair comparison contracts. |
| `fact_group_probes.py` | Exercise current bounded grouping and per-group rendering contracts. |
| `fact_group_pipeline.py` | Check those contracts in successive native builds, including cached reuse. |
| `selection_merge_probes.py` | Use configured production prompts/model settings to compare selections across neutral batches. `--pipeline` constrains only the selector's planning envelope to exercise production budget splitting; actual model context remains configured. |
| `reference_judgment_probes.py` | Probe the optional reference scorer with paraphrases, negation, partial answers, refusal/guess counterexamples and absent references, using the configured host model. |
| `historical/reasoning_comparison.py` | Historical September 9 reasoning investigation. It relies on dated input/output paths and reuses saved results. Retained for interpreting the original experiment, not as a current-contract validation runner. |

Current scripts allocate fresh output directories under `benchmark_runs`; never
substitute earlier results for current validation. `probe_support.py` provides
request recording, JSON writing, and fresh paths. Use the configured host Ollama
access described in `AGENTS.md`.

## Gemma / Clef memory decisions

`decision_comparison` is an isolated 20-case diagnostic panel for evidence
selection, person/project identity, and whether new evidence supersedes,
contradicts, or can coexist with a prior memory. It reuses/adapts neutral cases
from existing probes and includes a reduced reconstruction of the earlier
workshop keyholder miss. That reconstruction is a regression check, not an exact
replay of the historical failure. Each case records its origin.

```bash
.venv/bin/python -m benchmarks.experiments.decision_comparison --list-cases
.venv/bin/python -m benchmarks.experiments.decision_comparison --dry-run
.venv/bin/python -m benchmarks.experiments.decision_comparison
```

The host must already run Ollama 0.35.1+ with the configured Gemma model and
`clef-flash` installed. The harness never starts a server or downloads/substitutes
models. Use `--clef-model` for a different installed Clef tag.

Three arms distinguish model changes from question simplification:

- `gemma_decisions`: the configured model answers a flat JSON choice schema.
- `clef_decisions`: `/v1/systemone` receives identical state and typed questions.
- `gemma_pipeline`: the unchanged current retrieval selector, including its
  complementary selection prompt and supported-aspects/gaps output. This control
  applies to the six retrieval cases only.

The default makes **46 calls**, one attempt per case/arm, bounded by **60 calls
and 600 seconds**. There are no semantic retries, repair prompts or model judges.
Gemma retains configured decoding settings. Arms alternate order by case; timings
include model loading. Per-call residency, raw requests/responses, available
native timings/token counts, input hashes, model digests, frozen cases and code
hashes are saved beside incremental results and the terminal summary. Missing
server metrics remain `null`. Interrupted or unmatched comparisons are explicit.

For a smaller check, repeat `--case`; `--repeats` requests independent repetitions
without changing the questions. Adjust explicit budgets if necessary. An output
directory must be new. `--order grouped` keeps each model's calls together for a
warm-model comparison; the default `paired` order includes model-switching costs.
Neither mode unloads models explicitly. To run only the Gemma arms:

```bash
.venv/bin/python -m benchmarks.experiments.decision_comparison \
  --arms gemma_decisions gemma_pipeline
```

To replay a saved current-format selection request, label required evidence before
running it. Each `--required-group` lists interchangeable record IDs that cover one
requested aspect. `--optional-record` allows useful additional context without
making it necessary for a pass. These labels never reach the models.

```bash
.venv/bin/python -m benchmarks.experiments.decision_comparison \
  --selection-request path/to/recorded-request.json \
  --required-group M001 M003 --required-group M006 \
  --optional-record M002 --max-calls 3
```

The adapter checks that rebuilding and compacting the saved evidence preserves
every field and reference. It rejects unsupported shapes instead of dropping
context. The native selection contract is exercised with the complete frozen
candidate set, without re-indexing or re-encoding the store.

`summary.json` reports completed decisions, usefulness checks, matched wins and
regressions, and client latency by arm/task. `results.json` and each call directory
show the evidence behind those counts. A correct decision under a simpler Gemma
contract is evidence for that contract, not a Clef-specific improvement.

Identity and change cases supply the target mention or earlier memory. They do
not measure extraction omissions, identity candidate discovery, complete Build
quality, large-store recall or final answers. Inspect disagreements against the
supplied sources; do not tune the model or production prompts to this panel.

### October 5 comparison: retain Gemma in the pipeline

Ollama 0.35.1, `gemma4:12b` Q4_K_M and `clef-flash:latest` Q8_0 on an RTX 5080
with 16 GB VRAM. All **59 native requests completed on their first attempt**:
46 in the main panel, 10 in an unchanged-prompt repeat of four disagreements and
one positive control, and three for an archived LoCoMo input. Combined client
inference time was 416.1 seconds. There were no transport/schema failures,
cancellations or unfinished calls.

| Controlled decisions | Gemma, shared questions | Clef Flash |
| --- | --- | --- |
| Evidence selection | 6/6 | 4/6 |
| Identity matching | 7/8 | 7/8 |
| Changed / contradictory / compatible evidence | 6/6 | 6/6 |

The current production selector separately passed all six small retrieval cases.
These are diagnostic counts, not general accuracy estimates. Clef's three clear
regressions repeated: it excluded both equivalent location records, missed a
date supplied in a named speaker's source passage, and failed to reuse an explicit
speaker binding after a topic change. Its scored win chose `unresolved` where
Gemma chose `new` for an unnamed third party. Both can be reasonable representation
choices; that ambiguous label is not convincing evidence of a Clef advantage.
The original labels and raw results remain preserved.
Excluding both duplicate records also exposes a contract mismatch: independent
per-record choices need not form a complementary set. This result does not show
that Clef is generally worse at judging individual records' relevance.

The archived five-session LoCoMo request contains **34 records and five sources**.
All three arms missed `M001`, the only candidate citing John's explicit statement
that he wanted a pet but did not yet have one. Its retained statement incorrectly
describes an app discussion. The production selector reported John's pet status
as covered while selecting other records. This reproduces a real evidence-handoff
failure involving both poor retained interpretation and source selection;
switching to Clef did not repair it. It is a selection replay, not a fresh encoding
run or a new QA result.

On four identical requests with both models warm, median client latency was
**0.54 s for Gemma and 0.18 s for Clef**. In the paired run, the models displaced
each other from VRAM: observed resident footprints were approximately 7.9 GiB
and 11.9 GiB respectively, and many requests took 9–11 seconds after switching.
The larger recorded input also grew from 10,068 native Gemma input tokens under
the production contract to 14,804 under the per-record decision contract
(Clef reported 12,252 with its own tokenizer/template). The adapter itself has a
cost, and the warm speedup does not establish an application latency improvement.

Artifacts: `benchmark_runs/decision-comparison-20261005-first/`,
`benchmark_runs/decision-comparison-20261005-repeat/`, and
`benchmark_runs/decision-comparison-20261005-recorded/`. Their plans, code snapshots,
requests and results preserve the exact experiment. Later harness edits added
timeout metadata and clearer incomplete-run exit status; model questions were
not tuned. Keep the current production model; revisit deployment only with a
demonstrated useful workload and measured total cost.

The retired `contract_simplification_probes.py`, `reasoning_contract_probes.py`,
and `model_contract_comparison.py` tested an obsolete truth/synthesis pipeline.
Their source remains in Git at `3a48d39`; their saved outputs remain historical
evidence. Use an isolated checkout of that revision to inspect or reproduce them.
They are deliberately absent from current-contract runners and do not justify
keeping unused production prompts or schemas. September 10 results are described
in `DEVLOG.md` and `planning/unused_cleanup_2026_09_10.md`.

## Commands

Run from the repository root with the host Ollama server already running:

```bash
.venv/bin/python -m benchmarks.experiments.truth_scope_probes
.venv/bin/python -m benchmarks.experiments.fact_group_probes
.venv/bin/python -m benchmarks.experiments.fact_group_pipeline
```

The historical reasoning runner lives under `historical/`:

```bash
.venv/bin/python -m benchmarks.experiments.historical.reasoning_comparison --help
```

Its modes (`probes`, `diagnose`, `recommended`, `grounded`, `natural`,
`unconstrained`, `builds`) depend on dated paths/settings in that file and can reuse
prior results. Inspect those prerequisites before invoking a mode; it is not a
fresh current-pipeline benchmark. Existing historical artifacts were not migrated.

Current selection merge probes use `mycelium.toml`, retain exact requests and
timings in fresh directories, and perform three trials per neutral case:

```bash
.venv/bin/python -m benchmarks.experiments.selection_merge_probes
.venv/bin/python -m benchmarks.experiments.selection_merge_probes --pipeline
.venv/bin/python -m benchmarks.experiments.reference_judgment_probes
```

These small contract probes do not establish benchmark recall, QA accuracy or
compute improvements on large stores.

Required source-participant assignments have direct and native routing probes:

```bash
.venv/bin/python -m benchmarks.experiments.participant_subject_probes
.venv/bin/python -m benchmarks.experiments.participant_subject_probes --pipeline \
  --case reporting_only_speaker --case same_speaker_two_sources \
  --case different_people_same_name
```

`--replay-failure PATH` accepts a retained discovery failure request. Completion
means the schema validated and routing finished; inspect `results.json` against
the source to assess assignment, identity and ownership separately.

## Current source attribution and page review

These probes use the configured host model in `mycelium.toml` and retain fresh
requests, responses, config, model inventory, per-call timings and completion:

```bash
.venv/bin/python -m benchmarks.experiments.attribution_contract_probes
.venv/bin/python -m benchmarks.experiments.agent_user_role_probes
.venv/bin/python -m benchmarks.experiments.page_review_pipeline
```

Attribution is assessed independently from page admission. An unplaced described
subject must retain its reference; a source reporter is not automatically a
subject. Page presentation must cover the eligible described subjects using their
own section domains. The direct contract also scores the primary page choice
separately. The role probe exercises both configured-user and no-user profiles,
including both endpoints of an explicit relationship. The page-review pipeline
checks evidence-scoped exclusions, other supporting evidence and combined-fact
projection across rebuilds. These tests do not establish overall page usefulness,
longitudinal wiki coherence or a whole-benchmark compute improvement.

## Source-grounded retrieval controls

`source_grounding_controls` compares claim-only, cited-source and oracle inputs
with controlled tools. `source_selection_probes` tests the production selection
contract with bounded source-backed candidates. `source_grounding_pipeline` uses
real indexing, selection and paired QA in fresh stores with deliberately seeded
claims. All use `mycelium.toml`, retain native requests and report execution
separately from source-reviewed answer quality. They do not measure extraction
quality or retrieval recall in a large corpus.

## Frozen daily-run ranked-claims control

After a terminal daily-driver run with frozen fixture/evaluator inputs:

```bash
.venv/bin/python -m benchmarks.experiments.ranked_claims_baseline \
  benchmark_runs/<production-run> --output benchmark_runs/<ranked-control> \
  --config-path mycelium.toml
```

The control clones each checkpoint and preserves admitted claims, source policy,
canonical reviews and identity metadata. It uses the same hybrid candidate ranker,
candidate/context budgets, source-backed renderer, QA model and judge, with direct
ranked claims instead of generative admission and generated fact prose. It makes
no changes to the production store. Ranked claims fill the token budget without
the production five-fact cap: a generated fact may bundle many claims, so equal
record counts would give the simple arm less evidence by construction. Effective settings, model weights and judge
identity must match. Raw requests, per-call timing, exact input database hashes
and terminal status are recorded.

This is a conditional retrieval/presentation comparison, **not a standalone Mem0
implementation or an independent ingestion benchmark**. Shared extraction and
organization/review work must be accounted separately. Indexes are rebuilt for
frozen snapshots; compare their document/query embedding traces before drawing
latency conclusions. Any source run with incomplete encoding remains diagnostic.

### Calendar-date contract

`python -m benchmarks.experiments.calendar_date_probes --pipeline` runs neutral
clock/date/range/relative/undated inputs against the production extraction
schema, then a native Build and retrieval check. Optional repeated
`--saved STORE SOURCE_ID comma_separated_expected_dates` replays preserved source
failures without changing production prompts. Requests, model digests, timings,
and pipeline snapshots are retained.
