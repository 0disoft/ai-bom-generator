# Architecture

Status: Maintained guide

## Version 1 data flow

Config v2 validates global IDs and derivation edges before adapting file
selection to the existing bounded collector pipeline. One collection feeds
`bundle.graph.assemble`. It partitions observed claims by owner, builds the
typed evidence graph and produces per-subject exporter views. The graph is
authoritative for relationships and typed values. The standard documents
remain projections, including their legacy completeness fields.

`bundle.store` stages evidence, projections, identifier mappings and reports
with the existing manifest-last writer. Local review checks those files
before comparison. The composite Action calls the CLI to verify bundle
outputs and publishes only the verified generation. Legacy file-based CLI
and Action contracts stay available for transition.

`bundle.snapshot.VerifiedBundle` reads a collected bundle through
`bundle.store` and freezes verified JSON for one invocation. Lazy indexes
serve graph traversal, claims, relationships and artifact observations.
`bundle.review` shares the current and baseline snapshots across policy
and comparison. `bundle.compare.records` supplies both comparison strategies.
Detailed mode handles moves, provenance and edge changes separately.

`review.diff.record_changes` exposes unmatched record pairs after multiset
cancellation. `bundle.impact` uses their exact declaration references and
one breadth-first traversal per model per relevant snapshot. It groups
witnesses without counting the same model twice. `bundle.policy` routes
validated rule versions to the direct evaluator or `bundle.policy_v2`.
Both reuse `bundle.policy_evidence` for claim status and explanation.
All extended reports remain read-only and reuse verified review inputs.

`bundle.cache.ProjectionCache` runs between assembly and publication.
It fingerprints the normalized subject view after collection and retains
unbound, strictly redacted exports. Per-run component hashes retain order
and multiplicity. Each key includes the tool and format revision, project,
subject and format-specific metadata. Rebinding and validation run on every
publication, including hits. `bundle.store.verified_contents` supplies
`bundle.compose` with the exact verified documents and crosswalks from
one read. Composition reverses scoped identifiers, joins explicit edges,
canonicalizes evidence, then uses the existing manifest-last publisher.

`bundle.plan` resolves bounded TOML plans, input namespaces and explicit
path overrides. `bundle.namespace` maps graph IDs and checks explicit
sharing against component revisions, claims and observations.
`bundle.projection` rewrites declared reference slots between unbinding and
rebinding. Publication preflight also serves read-only previews. A preview
can use the detailed snapshot comparator against a verified release.
Optional provenance participates in manifest-last staging and rollback
while remaining outside the list of authenticated v3 files.

Version 1.9 uses `app.collection_config` and `bundle.graph.assemble` for
generation and recollection. `bundle.attestation` consumes the hash of the
manifest read by `bundle.store`. Detached files use `reporting.publish`.
Legacy output sets pass through `app._publish_legacy` and
`review.verify._verify_legacy`.

Version 1.8 shares verified snapshots across `bundle.review.review_snapshots`,
coverage and `reporting.release`. The HTML renderer embeds a fixed local
search script. `bundle.mapping` consumes parsed exports captured by the
bundle verifier on demand. Ordinary review and verification do not retain
the export documents for mapping.

Version 1.3 resolves selected file ownership in `collectors.artifacts`.
The pipeline shares the path-to-owner/group mapping with header collection,
preflight and graph assembly. `bundle.graph` separates declarations,
observations and indexed subject views. The project ownership map is
excluded from subject views. `domain.model_claim` owns field aliases and
comparison rules used for warnings and typed graph claims.

Config 2.1 authorizes per-subject input paths. `collectors.model_metadata`
groups consumers by source and reconciles their claims independently.
`collectors.shards` validates local index entries and compares them with
the existing ownership map. Index-derived paths never enter file selection.
`bundle.coverage` uses the summary's field-state rules after verification.

## Boundary

AI-BOM Generator owns a local CLI, optional GitHub Action wrapper, collector
contracts, exporter mappings, warning taxonomy, and validation fixtures for
generating AI/ML bill-of-materials artifacts from a model project directory.

It consumes caller-owned local files: model cards, metadata manifests, selected
model artifacts or checkpoints, dependency lockfiles, training-code references,
dataset references, prompt references, eval references, and Git metadata.

It does not own model serving, model registry behavior, hosted storage,
vulnerability scanning, legal license decisions, compliance approval, or
training-data audits.

## Local preparation

`onboarding.py` creates a starter config only on explicit request. The
`check` and `generate` commands share option resolution, exporter prerequisites
and warning policy in `app.py`. The collector returns a separate `InputCheck`
when estimating artifact sizes. Only hashed evidence reaches exporters.

## Runtime Flow

1. Resolve the target model directory and explicit config.
2. Discover supported metadata and artifact inputs without mutating the caller project.
3. Normalize collector evidence with source locations and absence information.
4. Hash selected model artifacts with a deterministic digest algorithm.
5. Map one normalized evidence snapshot into every selected format. Both
   SPDX exporters share evidence helpers and build their own graphs.
6. Stage every BOM, the warning report and optional summary, then publish
   the manifest last. Directory runs always include a summary.
7. Fail on invalid required input, hash errors, or exporter errors; warn on missing optional metadata.

## Implementation boundaries

- `PathPolicy.validate_outputs` checks the complete set of requested paths
  before Action cleanup or CLI error-report handling. The generation use case
  also checks its destinations for direct callers.
- `exporters/registry.py` prepares the selected exporter before collection.
  CLI overrides and config defaults use the same lookup as shell completion.
- `collectors/pipeline.py` brackets collection with generation-marker checks,
  deduplicates packages and assembles sorted `NormalizedEvidence`. Model, Git,
  dependency and reference handling live in separate collector modules.

## Quality Attributes

- Maintainability: changes must preserve source-of-truth documents.
- Security: input paths, summaries, logs, and artifacts must avoid leaking secrets or private dataset contents.
- Operability: CI and local runs must distinguish success, warnings, and hard failures.
- Determinism: stable input should produce a byte-stable BOM and warning report.
  Summaries include measured elapsed time, and manifests include a run-unique
  generation identifier, so those two operational surfaces are intentionally
  invocation-specific.
- Honesty: generated BOM output must not imply evidence that was not collected.
