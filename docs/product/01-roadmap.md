# Roadmap

Status: Maintained guide

## Purpose

This roadmap keeps AI-BOM Generator small enough to ship while leaving room for
later exporter and CI integrations.

## Source of Truth

- Product decision: Build collector and exporter confidence before adding broad framework support.
- Related ADR: docs/adr/0001-initial-architecture-boundaries.md

## v1.0.0 development

The local graph, portable bundle, migration commands, subject-scoped exports
and directory review are implemented in the development tree.

## v1.1.0 development

Read verified collected bundles for lineage, reverse impact, detailed changes
and direct relationship policies.

## v1.2.0 development

Reuse unchanged projections by subject and format. Compose independently
collected model bundles into a verified release, retaining explicit links
and blocking incompatible snapshots. Incremental work stays local.

## v1.3.0 development

Generate model-aware v2 starters, explain selection before hashing and
share ownership and metadata comparisons across collection and publication.

## v1.4.0 development

Collect model-specific metadata, check Safetensors shard sets against
declared ownership and explain field coverage by subject.

## v1.5.0 development

Verify each collected input once per release review, reuse graph indexes
and share component fingerprints across model projections.

## v1.6.0 development

Compose independently named collections from explicit sources or a local
plan. Preview replacements, pin source evidence and record optional
provenance for namespaced and deliberately shared components.

## v1.7.0 development

Attribute detailed changes to affected models. Evaluate bounded path
policies with per-rule unknown handling and explain decisions from verified
evidence. Preserve the direct v1 policy contract.

## v1.8.0 development

Review verified releases offline in HTML, Markdown and JUnit. Summarize
affected models and policy decisions in Actions and inspect field retention
in each exported BOM.

## v1.9.0 development

Recollect trusted local inputs, compare normalized evidence and bind a
detached statement to the verified manifest. Maintain prior bundle fixtures
and check installed schemas against the public contracts.

## Current Status

- Releases through v0.8.2 include the local CLI, composite GitHub Action,
  CycloneDX JSON 1.7 (`cyclonedx-json-1.7`), partial `spdx-ai` preview, opt-in `spdx-json-3.0.1`
  and bounded parsing for the dependency formats named below.
- v0.9.0 covers output safety and internal maintenance. v0.10.0 adds local
  onboarding and selective warning policies.
- There is no approved post-v0.6 dependency format or hosted-service expansion.
  Maintainers may continue invariant testing, compatibility fixtures, release
  automation, and documentation synchronization without expanding public
  collection behavior.
- Items under Deferred, or decisions marked Proposed or Deferred in ADR 0003,
  still require an explicit product decision before implementation.

## Phase 0: Contract Baseline

- Lock the source-of-truth docs.
- Choose runtime, packaging, config filename, and first exporter.
- Keep CycloneDX JSON 1.7 schema validation passing for the implemented first exporter.
- Decide license, visibility, redaction default, no-network posture, and cache policy.
- Create fixtures for one complete and one sparse model directory.
- Define JSON summary, warning report, warning taxonomy, and exit-code taxonomy.

## Phase 1: Local CLI MVP

- Read one model directory.
- Parse discovered or explicit config and model metadata.
- Compute SHA-256 digests for configured model artifacts.
- Collect dependency, dataset, prompt, eval, and training-code references.
- Emit BOM output and missing-metadata warnings.
- Reject target-root escapes and symlink escapes by default.
- Prove secret-shaped values do not leak into summaries or warning reports.

## Phase 2: CI Integration

- Add GitHub Action wrapper around the CLI.
- Validate clean, warning-only, and fail-on-missing action modes.
- Defer artifact upload examples until upload behavior is explicitly designed.

## Phase 3: Exporter Expansion

- The second standards-backed exporter is implemented as the partial
  `spdx-ai` preview after CycloneDX fixtures stabilized.
- Deterministic output compatibility tests cover both exporter paths.
- Consider bridges to registry, release, or provenance tooling only after local generation is solid.

## v0.3.1 Hardening

- The producer-owned generation marker contract for multi-file model snapshots
  shipped in v0.3.0 and remains the baseline for cross-file consistency claims.
- Add bounded performance regression evidence for 100, 500, and 1,000 declared
  components. Record time and memory budgets before optimizing schema validation.
- Add an optional machine-readable hard-failure report without changing the
  existing exit-code contract or default terminal behavior.

## v0.4.0 Dependency Expansion

- The parser boundary now preserves package source, channel or index, platform,
  revision, and artifact hash evidence without flattening unavailable fields.
- Bounded unified conda-lock v1 support is implemented with realistic Conda and
  pip package fixtures. Evaluate Poetry and Pipenv only after this boundary is
  stable, using real fixtures instead of filename-only detection.
- Keep dependency discovery explicit and config-driven. Unsupported or malformed
  files must continue to warn without fabricating package components.

## v0.5.0 Dependency Compatibility

- Add a publication-safe conda-lock corpus whose field ordering and combinations
  mirror public upstream v1 fixtures across Linux, macOS, Windows, noarch Conda,
  private-channel placeholders, MD5-only records, and pip wheel/sdist entries.
- Keep the corpus offline and synthetic while recording which upstream shapes
  each fixture protects.
- Defer new dependency formats until the existing conda-lock boundary has
  fixture-backed compatibility evidence.
- Add bounded Poetry 2.x lockfile support only after the parser boundary is
  format-owned, preserving sources, revisions, markers, and artifact hashes
  without inferring selected dependency groups or resolving the environment.
- Preserve separate Poetry 2.0 category-era and Poetry 2.1 group-era fixture
  shapes in a publication-safe compatibility corpus required by release packaging.

## v0.6.0 Pipenv Compatibility

- Add bounded `Pipfile.lock` specification 6 parsing behind the existing
  parser-neutral package-source evidence boundary.
- Preserve exact versions, hashes, extras, markers, declared indexes, Git
  references, remote files, and local path locators without resolving or
  opening package sources.
- Treat `default` and `develop` as organizational evidence, not proof that a
  dependency group was selected.
- Reject duplicate JSON keys and bound JSON depth, source count, package count,
  and artifact hash count before exporting package evidence.
- Preserve lockfiles generated by exact Pipenv 2023.12.1 and 2026.6.2 releases
  as a source-distribution compatibility corpus with reviewed provenance.

## v0.7.x CLI and validation

- Bound artifact discovery and allow lower scan and hash limits. Add sensitive
  metadata warnings and offline Bash and PowerShell completion.
- Check documentation contracts and upstream SPDX reference fixtures in CI.

## v0.8.x SPDX interoperability

- Generate opt-in `spdx-json-3.0.1` with explicit creator and creation time.
  Preserve extra evidence in comments and check actual CLI outputs against
  upstream schemas, SHACL and the independent Python object model in CI.

## v0.9.0 Output safety and maintenance

- Validate Action and CLI destinations before stale-file cleanup.
- Separate collector responsibilities and centralize exporter preparation.
- Preserve generation order, warning policy and existing format contracts.

## v0.10.0 Local onboarding

- Offer starter TOML, read-only project checks, machine-readable byte estimates
  and repeatable warning-code selection with CLI help and completion.

## v0.11.0 Standards and multi-format generation

- Generate several BOMs from one evidence snapshot and commit them together.
- Map compatible SPDX independently of the preview. Preserve explicit source
  information and distinguish evidence from installed dependencies.

## v0.12.0 Large local projects

- Limit total dependency input and collected records across declared files.
- Preserve output order with opt-in concurrent hashing and incremental JSON writes.
- Track large artifact, directory, lockfile and export costs separately from PR checks.

## v0.13.0 Local model evidence

- Preserve source locations and disagreements across all three exporters.
- Allow independent selection of bounded header, configuration and model
  card inspection under ADR 0007. Keep classification and execution out of scope.

## v0.14.0 Release review

- Check committed manifests and optionally compare artifact hashes against local inputs.
- Compare same-format BOM evidence independently of document identifiers.
- Gate changes in the Action using a caller-provided local baseline.

## Deferred

- Hosted registry.
- Vulnerability scanning.
- Dataset auditing.
- Legal compliance scoring.
- Automatic support for every ML framework.

## Review Blockers

- A roadmap item expands into a platform before the local CLI is proven.
- A phase depends on private services, credentials, or hosted accounts.
- The change weakens validation or skips required evidence.
- The change relies on generated, cache, or build output as source truth.
