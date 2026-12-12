# Product Specification

Status: Accepted contract

## Purpose

This document defines the first usable shape of AI-BOM Generator.

AI-BOM Generator reads a local model project directory and creates a machine-readable
bill of materials for AI artifacts. It focuses on evidence collection and exporter
mapping, not on proving that the evidence is complete or legally sufficient.

## Source of Truth

- Product decision: Evidence-first AI/ML BOM generator for local model project directories.
- Related ADR: docs/adr/0001-initial-architecture-boundaries.md

## Version 1 contract

A release bundle covers one or more explicitly identified model subjects.
Its graph preserves typed declarations, observations and explicit lineage.
Artifact selection, byte limits and dependency budgets apply to the whole
collection. Config v2 generation requires a bundle. Config v1 also supports
the existing single-file and directory contracts. A v1 Action defaults to
a bundle and can select multiple formats. The sections describing MVP file
outputs below apply to the legacy interface.

Version 1.1 adds read-only analysis of collected bundles. Traversal follows
recorded edges, including ownership. Policy rules test direct links, claims
and observations. Unknown evidence stays visible and can block a CI run.
Detailed comparison is opt-in. Existing bundle, export and default comparison
schemas remain stable.

Version 1.2 adds opt-in incremental export and offline composition. New
generation always measures the current artifacts. Composition consumes
previously collected evidence without reading the original model directory.
It preserves blocked warning decisions and requires compatible shared Git,
generation and coverage context. Recheck the combined model directory
before treating a composed snapshot as current evidence.

Version 1.4 adds config 2.1 for caller-selected model metadata and
Safetensors index paths. Selection remains independent of index contents.
The coverage command reads verified evidence, separates field coverage
from shard completeness and preserves unknown results.

Version 1.5 combines verification, optional direct policy and optional
comparison in one local review. Each stage consumes the same verified
collection per input. A recorded warning block remains binding. Independent
commands keep their existing contracts. Projection caching may reuse
fingerprints within a generation only, after fresh collection and hashing.

Version 1.6 allows opt-in source namespaces, local declarative plans,
evidence pins and preview of cross-source links or replacements. Only
explicitly matched components with agreeing evidence may share a graph
node. Model identities remain distinct. The combined release retains one
relative artifact namespace and at most 32 subjects. Optional provenance
is separate from the portable manifest and its verification boundary.

Version 1.7 enables optional change impact on detailed comparisons and
read-only policy explanations. A separately versioned local policy supports
bounded paths, quantifiers, per-rule unknown decisions, changed-only selection
and evidence, revision and content comparisons. No expressions or user code
are evaluated. Existing direct rules and bundle contracts remain available.

## Version 1.9 release evidence

Recollection measures evidence reproducibility independently of exporter
format and release policy. Operators supply their own local model and config.
A detached in-toto Statement v1 can accompany any verified v3 bundle,
including an imported or blocked release. Authentication and approval
remain external. Nothing is uploaded or signed by the CLI.

## Version 1.8 release review

Reviewers can trace a model to coverage gaps, evidence sources, change
paths and rule outcomes without opening the original project. Reports omit
raw claim values. Models without a coverage profile remain unassessed.
Export mapping distinguishes omissions from transformations per subject
and format. These observations do not change release decisions.

## Local onboarding

- `init` suggests a reviewable config from a fixed set of root filenames.
  Version 1.3 adds `--v2 --model-id` and explicit `--v2 --multi-model`
  discovery of local model filenames under the usual artifact limits.
  By default it writes to stdout. Only explicit `--output` may create a new
  file, limited inside the project to its root `aibom.toml`.
- `check` performs read-only input preflight with strict redaction and reports
  estimated artifact count and bytes. It never emits a BOM or hashes artifacts.
  Use `--explain` for model totals, overlapping patterns and unlinked IDs.
- Both `generate` and `check` support repeatable CLI warning selection via
  `--fail-on CODE`. Bundle reports use the contracts below.

## MVP Input

- A target model directory.
- Optional explicit config file path. The approved MVP config filename and
  schema are `aibom.toml` and config schema v1. When no explicit config path is
  provided, the CLI discovers only `<model-directory>/aibom.toml`.
- Model card or model metadata file when present. MVP discovers an in-root
  `MODEL_CARD.md` path by default. ADR 0007 permits opt-in extraction of
  allowlisted model card, config.json and selected artifact header fields.
- Model artifact or checkpoint files selected by explicit patterns.
- Dependency files declared explicitly in config. Bounded parsers read
  `uv.lock`, Poetry 2.x `poetry.lock`, Pipenv `Pipfile.lock` specification 6,
  requirements files, and unified conda-lock v1 YAML into normalized package
  evidence while preserving the
  original file reference. Automatic
  discovery, recursive includes, dependency or environment solving, downloads,
  and completeness claims remain out of scope.
- Dataset, prompt template, eval dataset, and training script references from
  discovered or explicit config.
- Git commit reference when the target project is a Git repository.

## MVP Output

- A single BOM by default. The local CLI can explicitly select multiple
  formats with `--output-dir`. They share one collection, warning report,
  summary and manifest. Explicit legacy Action paths retain their single-format contract.
- A warning report for missing or ambiguous metadata.
- Stable JSON output for automation.
- An optional versioned hard-failure report for CI consumers that cannot parse
  terminal prose.
- Non-zero exit code for invalid input, unreadable required files, digest failures, or invalid exporter output.

## Initial Collector Boundaries

- Collects file paths, hashes, declared metadata, references, and warnings.
- Does not inspect private dataset contents unless a future explicit mode is designed.
- Does not infer dataset licenses from names, URLs, or comments.
- Does not claim model safety, bias status, vulnerability status, or regulatory compliance.
- The collector and exporters do not perform network access, telemetry, hidden
  caching, or target-directory mutation. The GitHub Action may download its
  approved pinned runtime and locked dependencies into `RUNNER_TEMP` without
  resolving or mutating the caller project.

## Exporter Direction

SPDX AI and CycloneDX ML-BOM are the candidate output families because they already
model AI artifacts, datasets, configurations, and provenance-oriented metadata.
CycloneDX JSON 1.7 is the approved first implemented exporter and must remain
schema-validated. The `spdx-ai` exporter is an approved preview mapping to SPDX
3.0.1 AI Profile terms with partial conformance only; it must not fabricate
unavailable supplier, download, release-time, safety, metric, or sensitive-data
metadata.

## Implemented Decisions

- Runtime: Python 3.12 is the compatibility floor. Package metadata and hosted
  CI currently support Python 3.12, 3.13, and 3.14; future interpreters require
  an explicit compatibility update.
- CLI adapter: `argparse` is approved, with application and domain layers kept framework-independent.
- Repository license: Apache-2.0 is approved.
- Package metadata: `pyproject.toml` with setuptools build backend is approved.
- Schema validation dependency: `jsonschema>=4.25,<5` is approved.
- Python requirement parser dependency: `packaging>=24,<27` is approved.
- YAML parser dependency: `pyyaml>=6.0.3,<7` is approved for bounded conda-lock
  v1 parsing through a restricted safe loader.
- Project lockfile: `uv.lock` is approved.
- Config filename and schema: `aibom.toml` plus config schema v1 is approved.
  Automatic config discovery is limited to `<model-directory>/aibom.toml`.
- First exporter: CycloneDX JSON 1.7 (`cyclonedx-json-1.7`) is implemented first and must stay schema-validated.
- Second exporter: `spdx-ai` emits an SPDX 3.0.1 AI Profile preview with local
  preview contract validation and explicit unsupported-field notes.
- Opt-in `spdx-json-3.0.1` maps Core/Software/AI evidence using an explicit
  document creator and timestamp. CI checks the compatible output and the
  expected rejection of the `spdx-ai` preview separately under ADR 0006.
- Lockfile support set: explicit config-declared dependency file references,
  with bounded local parsing for `uv.lock`, Poetry 2.x `poetry.lock`, Pipenv
  `Pipfile.lock` specification 6, requirements files, and unified conda-lock v1
  YAML. Parsing may be disabled per reference with `parse = false`.
  Supported parsers share one normalized source-evidence boundary that preserves
  directly evidenced locator, channel or index, platform, revision, and artifact
  hash fields.
- Model artifact discovery defaults: off; config or explicit CLI opt-in is approved.
- Redaction default: strict redaction is approved for CLI and terminal output.
- GitHub Action runtime: the composite action prepares Python 3.12 and pinned
  uv as declared in `action.yml`, disables persistent GitHub caching, and keeps its environment
  and uv cache under `RUNNER_TEMP`.
- Validation needed before merge: VALIDATION.md.

## Large projects

Check and generate use the same dependency run limits and declaration order.
Only generate hashes artifacts. A run can use up to four hashing workers, with
one by default. See `docs/engineering/03-performance-budget.md` for limits,
accounting and benchmark methodology.

## Release review

Verification and comparison read local, caller-owned outputs without
regenerating them. Verification covers manifest consistency and optional
model artifact digests. Origin authentication, external BOM conversion,
baseline downloads and remote comments are outside this scope.
The Action can compare to an explicit baseline and append aggregate counts
to the job summary. Omit both comparison inputs to retain generation alone.

## Review Blockers

- The change treats generated BOM output as proof of provenance.
- The change adds implicit network access or hosted registry behavior.
- The change reads dataset contents without an explicit privacy and retention decision.
- The change weakens validation or skips required evidence.
- The change relies on generated, cache, or build output as source truth.
