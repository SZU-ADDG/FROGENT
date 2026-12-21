# FROGENT Revision: Minimal Author Input & Decision Checklist

This record documents the minimal external author inputs required during manuscript revision that could affect formal claims or statistical conclusions. The original submission radar chart, legacy eight-task headline figures, legacy HLE designation, and legacy scorer were retired from the revision scope in favor of the frozen 12-model exposed paired panel (Protocol A) and task-selected endpoint comparison (Protocol B). No API keys, license files, access tokens, or other credentials are included or requested.

All verifiable evidence and boundaries are indexed in `docs/manuscript/revision-evidence-ledger.md`.

## Confirmed Code-Audited Facts

- FROGENT performs no task-specific parameter training or fine-tuning on its underlying language models.
- Agent specialization is achieved strictly at inference time through role contracts, typed schemas, evidence admission gates, memory policies, and MCP tool permissions.
- Active role contracts contain no few-shot benchmark demonstrations.
- Direct baseline arms run statelessly without FROGENT prompts, tools, files, persistent memory, prior outputs, or gold answers; paired FROGENT Protocol A arms receive frozen gold-blind tool evidence, and gold references are accessed only during post-inference scoring.
- Production persistent memory is strictly isolated from benchmark evaluation cells; all eight benchmark tasks are reported transparently as exposed evaluations rather than hidden held-out generalization tests.

| Priority | Item Confirmed | Minimal Fields | Accepted Format | Triggered Audit | Scope Narrowing If Unavailable |
| --- | --- | --- | --- | --- | --- |
| P1 | Production and benchmark provider/model configurations | Per-claim agent, provider, endpoint, model/checkpoint version, I/O schema, key parameters, access conditions, fallback, execution date (including 3D generation and peptide/RNA docking) | Redacted YAML/JSON/CSV tables, run manifests, versioned logs (zero credentials) | Complete claim-to-provider matrix; tag capabilities as live, component-validated, case-study-only, deferred, or removed | Remove unverified endpoint/model claims; retain bounded validated runs and explicit `not_measured` labels |

## Delivery Notes

1. Public repository: `https://github.com/SZU-ADDG/FROGENT`; public web platform: `https://frogent.szuaddg.com`.
2. Any retained production provider claim must bind to a versioned, credential-free manifest.
3. Licensed MDockPeP2 validation uses an existing local installation without redistributing licensed software or third-party weights.

## Evidence Discipline

- Versioned manifests, per-case outputs, and failure logs across all 12 models are the authoritative source for all benchmark figures.
- All conclusions follow exact deterministic replay without presupposing effect direction or significance.
- Any unverified production or training details remain explicitly bounded in both the manuscript and response to reviewers.
