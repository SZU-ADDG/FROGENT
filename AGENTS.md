# FROGENT Agent Instructions

## Core Working Principles

- Understand and fulfill every user requirement end-to-end, verifying all key deliverables against explicit acceptance criteria.
- Maintain this `AGENTS.md` file whenever architecture, conventions, or safety boundaries evolve.
- Keep the repository clean and organized; stage temporary artifacts inside dedicated scratch locations and remove temporary clutter before delivery.
- Prioritize verifiable end results over scaffolding; never skip required validation or regression steps.

## Purpose-First Design & Complexity Budget

- The primary objective is always to improve FROGENT's real scientific capabilities: retrieval, deep literature research, memory management, qualitative scientific judgment, and reliable tool use.
- The top-level repository must expose the Agent product structure directly: `agent/`, `skills/`, `mcp/`, `app/`, `evaluation/`, `tests/`, `docs/`, `scripts/`, and `runtime/`. Do not hide the product behind wrapper directories, hidden `.runtime/` folders, duplicated source snapshots, or legacy migration logs.
- Keep only active product capabilities, current quality evidence, and required operational entry points in the active tree. Retired compatibility layers, superseded snapshots, and historical refactor logs remain recoverable through Git history.
- Documentation, tests, benchmarks, and engineering infrastructure serve concrete improvements in agent behavior or scientific decision quality; keep complexity proportional to the scientific question.
- Prefer small, complete, decision-driving experiments over sprawling evaluation harnesses; every change should produce a verifiable improvement in agent behavior or clearly rule out a flawed direction.

## Scientific Agent Workflow Guidelines

- Build complete end-to-end agent workflows before micro-ablating individual sub-steps.
- Classify every scientific problem as `qualitative`, `quantitative`, or `hybrid`. A calibrated discriminator covering the requested design space may drive quantitative search; when no calibrated discriminator exists or key scientific trade-offs remain, the agent generates and ranks knowledge-grounded hypotheses.
- Use domain knowledge, literature memory, medicinal-chemistry experience, and mechanistic reasoning to generate differentiated, prioritized hypotheses with clear rationales—even when full pre-experimental validation is unavailable.
- Use scientific tools to calibrate hypotheses, detect contradictions, exclude physical/chemical failures, and re-rank candidates. Always distinguish knowledge-driven hypotheses, computational signals, literature evidence, and experimental facts.
- Present actionable recommendations, rankings, expected gains, and trade-offs first, followed by minimal necessary uncertainty bounds and the most informative falsification experiment. Uncertainty should update confidence, rank, or experimental choice rather than suppress useful judgment.
- Combine database routing, open-access full text, citation expansion, and model priors during retrieval; model priors may propose candidates to check, but external primary sources must verify every claim before admission into working memory.
- Delegate large literature batches to isolated parallel reader subagents so the main orchestrator receives only structured evidence records and explicit failure notices, preventing context pollution.
- Encode database, RDKit, structural analysis, docking, PLIP, and retrosynthesis workflows as executable Skills with explicit applicability domains and failure conditions.
- Evolve working memory through schema-gated evidence admission, checkpoints, provenance-preserving summaries, and versioned revocations so context compaction never loses critical decisions.
- Do not impose arbitrary fixed wall-clock timeouts on research runs by default; stop based on evidence sufficiency, query/tool budgets, convergence, explicit tool failure, user instruction, or optional deployment caps.
- Configure external provider credentials strictly on demand via `.env`; local harness verification and frozen replay must run without credentials.

## Core Terminology & Architecture

- Always keep the term `runtime` consistent across code and documentation.
- FROGENT's three core product capabilities are biomedical retrieval, qualitative scientific judgment, and reliable scientific tool execution; every module must directly support retrieval quality, decision quality, or tool-use reliability.
- Keep raw literature hits, screening ledgers, qualified evidence, and final synthesis in separate layers; unscreened raw results must never enter working memory.
- The harness owns context assembly, policy checks, state transitions, tool budgets, evidence admission, typed event emission, stop conditions, and checkpoint recovery.

## Evaluation Discipline

- Evaluations exist to measure whether FROGENT retrieves better evidence, makes stronger scientific decisions, manages memory cleanly, or uses tools more reliably; static checks validate repository boundaries only.
- Primary acceptance signals include task success rate, anchor-evidence recall, citation and provenance fidelity, counter-evidence retention, memory isolation and revocation, tool-failure recovery, and measured latency/resource usage. Unmeasured metrics (e.g., closed-provider tokens or energy) must be labeled `not_measured`.
- Use live providers to verify real-world availability and compact frozen snapshots to prevent regressions. Never alter ground-truth labels, thresholds, or scoring definitions to inflate scores.
- Treat in-repository benchmark cases as exposed evaluations rather than hidden held-out generalization tests.
- Retain negative results, timeouts, provider errors, and failed calls explicitly—they directly guide targeted engineering fixes.

## Operational & Repository Safety Boundaries

- Restrict all file creation, edits, refactoring, and cleanup strictly within the repository root; verify resolved paths remain inside the repository and reject symlinks escaping the workspace.
- Never commit API keys, tokens, credentials, licensed third-party software, model weights, runtime databases, or raw user conversation data; scan newly integrated assets for secrets before staging.
- Never reintroduce retired directories (`sources/`, `copy-plan/`, `plugins/`) into the active tree.
- Keep `agent/` and `app/` Python modules at or below 260 lines and keep tracked files under 10 MiB (`scripts/audit_repository.py`).

## Deletion Safety

- Treat deletion as high-risk. Do not run unreviewed destructive commands (`rm -rf`, ad-hoc `shutil.rmtree`) over project or experiment roots, and never construct deletion paths from optional manifest fields.
- Before deleting any directory or dataset, perform three independent checks: (1) semantic scope (list targets, purpose, file counts, total size, and verify nothing active is affected), (2) path safety (validate non-empty resolved absolute paths strictly beneath an explicit target root; permanently refuse `.`, `/`, repository root, and active output roots), and (3) recovery verification (confirm no active process holds the files and preserve a verified read-only summary bundle if archiving a completed run).
- Abort immediately if any path is empty, relative, a symlink escape, unexpectedly broad, or linked to an active task.
