# FROGENT Harness

## Definition

The FROGENT harness is the control plane surrounding models, Agents, Skills, web apps, and MCP providers. It governs per-job context assembly, planning, routing, policy checks, tool execution, evidence admission, state transitions, typed event emission, stopping rules, and recovery.

The language model proposes the next intent; the harness determines whether that intent is permitted, which data layer stores the output, which records qualify for working memory, and when the job terminates.

## Current Control Loop

```mermaid
flowchart LR
    A["Flask /api/chat"] --> B["WebResearchManager"]
    B --> C["ResearchService typed router"]
    C --> D["Research evidence workflow"]
    C --> E["Qualitative design workflow"]
    C --> F["Molecular ADMET workflow"]
    C --> G["Docking / PLIP workflow"]
    C --> M["TrioWorkspace MCP tasks"]
    D --> H["EvidenceLedger + ResearchMemory"]
    E --> I["DesignMemory + calibration findings"]
    F --> J["Exact molecular lineage"]
    G --> K["Exact target / pocket / pose lineage"]
    M --> N["Owner-isolated task + verified artifacts"]
    H --> L["Typed events + SSE"]
    I --> L
    J --> L
    K --> L
    N --> L
```

The current runtime supports typed research, design, molecular, and docking paths; bounded conversation context; evidence admission and revocation; project-contained artifacts; persistent research, conversation, and design memory; typed events; safe partial failures; and provider/model boundaries without arbitrary default wall-clock timeouts.

TrioWorkspace integrates five private asynchronous engines through a project-contained stdio MCP adapter. The harness stores typed submissions and task IDs, polls owner-isolated status, and admits completed outputs only as byte-size and SHA-256 verified project-local artifact references. The HMAC secret stays inside a one-shot remote relay and is never exposed to the local runtime, Skills, events, or model context.

Remaining architectural convergence items:

- Mixed research + design + molecular/docking requests require composed multi-capability plans; automatic routing currently prioritizes single primary paths.
- `DesignCalibrator` provides a typed production hook; concrete calibration requests run only when a matching executor is configured and verified structure, target, pocket, or evidence inputs are available.
- Quantitative design produces typed optimizer handoffs; live evolutionary, Bayesian optimization, or RL executors require stable capability and result-feedback contracts.
- Attachment metadata enters the app boundary; design and molecular reasoning should select attachment contents strictly by artifact policy.

## Target Components

```mermaid
flowchart LR
    APP["App adapter"] --> H["FROGENT harness"]
    H --> CTX["Context assembler"]
    H --> PLAN["Planner and router"]
    H --> JUDGE["Qualitative judgment"]
    H --> SKILL["Skill runner"]
    H --> POLICY["Policy gate"]
    H --> EXEC["Capability executor"]
    EXEC --> REG["Capability registry"]
    REG --> MCP["MCP providers"]
    EXEC --> ART["Artifact store"]
    H --> EV["Evidence gate"]
    EV --> LEDGER["Evidence ledger"]
    H --> EVAL["Progress evaluator"]
    H --> STATE["Job state store"]
    H --> EVENT["Typed event sink"]
```

| Component | Single responsibility |
|---|---|
| App adapter | Authenticate, normalize requests, stream events, expose artifacts |
| Harness controller | Apply transitions and budgets; own the job loop |
| Context assembler | Load bounded user input, approved evidence IDs, artifact refs, and required history |
| Planner and router | Emit typed commands with reasons and targets |
| Qualitative judgment | Classify the decision regime; generate and rank knowledge-led hypotheses before calibration |
| Skill runner | Activate task procedures without owning provider URLs |
| Policy gate | Check phase, capability allowlist, limits, consent, and data boundaries |
| Capability executor | Resolve stable capability IDs and normalize provider results |
| Evidence gate | Preserve raw records, apply screening decisions, admit qualified excerpts |
| Progress evaluator | Measure task progress, detect repetition, request input, or stop |
| Stores | Persist state, artifacts, evidence, and traces through separate interfaces |
| Event sink | Convert typed events to SSE, WebSocket, CLI, or test traces at the boundary |

## Job loop

1. Create `ExecutionContext` and snapshot an exact evidence `as_of` date.
2. Enter `intake`; validate the request, files, identity, consent, and job limits.
3. Assemble a bounded context from user input, approved evidence IDs, artifact references, and the minimum necessary conversation state.
4. Enter `planning`; activate the relevant Skills and produce a typed `HarnessCommand`.
5. Classify the decision as `qualitative`, `quantitative`, or `hybrid`. A discriminator qualifies only when it matches the user's objective, is calibrated for the current domain, and covers the candidate space.
6. For qualitative or hybrid work, create a typed `HypothesisPortfolio` inside planning. Generate it from world knowledge, medicinal-chemistry experience, mechanistic reasoning, and verified precedent before broad scoring; expose the action as a `judgment` Agent event.
7. Apply `HarnessPolicy` and the phase-transition table before delegation or capability execution.
8. Execute one command. Store large or raw results as artifacts and return a normalized `ToolResult`.
9. Use tools to validate identity, catch hard conflicts, calibrate confidence, and rerank hypotheses. An unavailable or inconclusive tool leaves a knowledge-led hypothesis active; an immutable-constraint violation or hard contradiction can reject it.
10. Route literature results through `EvidenceLedger`. Keep excluded and uncertain factual records outside working memory while retaining clearly labeled design hypotheses in the decision portfolio.
11. Reconcile admitted evidence after every new screening decision, correction, or retraction.
12. Enter `evaluation`; measure progress, hypothesis diversity, decision usefulness, repeated actions, errors, and remaining budget.
13. Persist a checkpoint and emit typed events. Continue, request input, complete, fail, or honor cancellation.

One loop iteration performs one externally visible decision. This keeps traces replayable and avoids recursive Agent-to-Agent execution.

## State and memory boundaries

`HarnessState` stores control data only: `run_id`, `as_of`, phase, counters, admitted evidence IDs, last target, and error. Raw prompts, full documents, provider payloads, model traces, and tool outputs stay outside the state object.

| Layer | Contents | Context eligibility |
|---|---|---|
| Conversation history | User-visible messages | Selected by context policy |
| Job state | Phase, limits, IDs, checkpoints | Always small |
| Artifact store | Files and raw provider payloads | Referenced on demand |
| Evidence ledger | Raw records and all screening events | Queried for audit or screening |
| Working memory | Qualified evidence excerpts and task facts | Directly available to planner |
| Design memory | User-grounded constraints, full hypothesis portfolio, calibration findings, rank revisions, answer versions | Available to design resume and recalibration |
| Synthesis | Claims linked to evidence and counterevidence IDs | Available after validation |

Local memory is scoped by `user_id`, `conversation_id`, and `job_id`. Promotion to longer-lived memory requires an explicit policy and provenance-preserving summary.

## Stop and recovery policy

The harness stops on a completed acceptance condition, required user input, user cancellation, policy denial, exhausted budget, repeated no-progress actions, an unrecoverable provider failure, or the absence of any actionable hypothesis after hard constraints are applied. Missing prediction coverage alone does not stop qualitative judgment. Every stop carries a reason and final phase.

Checkpoint after each tool result, evidence decision, design revision, and synthesis update. A resumed job reloads IDs and state, reconciles evidence eligibility, rehydrates artifacts through references, and deterministically rerenders saved design findings without regenerating the portfolio.

## Evaluation surface

Deterministic tests cover transitions, capability allowlists, budgets, memory admission, evidence revocation, and typed events. Scenario evaluations should cover anchor-record recall, near-miss retention, negative evidence, duplicate study families, preprints, corrections, retractions, provider errors, cancellation, and concurrent jobs.

Useful trace metrics include unsupported factual-claim rate, citation precision, anchor recall, screening agreement, hypothesis diversity, recommendation stability after calibration, hard-block accuracy, experiment value, memory admission count, evidence revocations, tool failure rate, and time to an acceptance condition.

For the layered implementation matrix, five-case semantic evaluation, and claim boundaries of qualitative scientific judgment, see
[QUALITATIVE_JUDGMENT.md](QUALITATIVE_JUDGMENT.md).

## Remaining integration sequence

1. Compose mixed literature, qualitative judgment, ADMET and docking requests into one bounded capability plan.
2. Bind admitted evidence IDs and computational artifact IDs directly to design hypotheses.
3. Add executable quantitative optimizer capabilities with objective, constraint, applicability-domain and stop-rule lineage.
4. Add hypothesis supersession/revocation controls for experimental feedback.
5. Extend semantic scenario evaluations across new molecule, peptide, target and route decisions.
