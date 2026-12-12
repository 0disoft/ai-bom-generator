# Changelog

## v1.9.0

First public 1.x release. The development milestones below are included in this release.

- Preserve output consistency on interrupted publication and surface rollback errors.
- Improve strict redaction, multiline requirements parsing and deep path matching.
- Reuse checked schemas across model exports and bound redaction caches.

- Recollect local evidence and distinguish identity from semantic agreement.
- Create unsigned in-toto statements and verify their bundle binding.
- Check public schemas against the wheel and exercise v1.8 bundle compatibility.

### v1.8.0 development milestone

- Generate standalone HTML, Markdown and JUnit reports from verified bundles.
- Show model impact and policy decisions in Action summaries and expose an
  optional local report via `report-path`.
- Compare selected evidence fields with actual exports using `inspect --mapping`.

### v1.7.0 development milestone

- Trace added, changed and removed evidence to affected models with
  `diff --detailed --impact` or the same options on `review`.
- Add policy v2 with bounded graph paths, all/any/none quantifiers,
  per-rule unknown handling and baseline comparisons.
- Explain policy results with source locations and guidance. Include
  affected model counts and policy findings in bundle Action summaries.

### v1.6.0 development milestone

- Namespace independent inputs with `compose --source ID=DIR`. Keep
  positional composition and the v3 manifest compatible.
- Add local TOML plans with optional evidence pins, explicit component
  sharing, source replacements and qualified cross-input links.
- Preview without writes, compare against a baseline and optionally save
  a provenance report mapping source IDs to combined graph IDs.

### v1.5.0 development milestone

- Add `review` for combined release gates and use it in bundle-mode Actions.
- Share read-only graph indexes and comparison records across analysis commands.
- Reuse component fingerprints across subjects and version each export projection.
  Earlier cache entries rebuild automatically. Artifact hashing still runs.

### v1.4.0 development milestone

- Add opt-in config 2.1 for per-model config JSON, model cards and
  Safetensors indexes. Existing v1 and v2 input semantics remain unchanged.
- Record index SHA-256 and per-owner shard counts. Distinguish missing,
  unselected and multiply assigned shards without exposing tensor names.
- Explain field coverage, conflicts, sources and remediation with
  `coverage BUNDLE --by-subject` on verified collected bundles.

### v1.3.0 development milestone

- Generate v2 starters directly with optional model IDs or multi-model
  discovery. Preserve the default v1 starter.
- Add opt-in explained preflight with model totals, unlinked references and
  overlapping includes. Default check reports retain their schema versions.
- Resolve artifact ownership once for model headers, observations and exports.
  Share field aliases and conflict comparisons. Reordered architecture and
  base-model lists and unknown values no longer create spurious conflicts.
  Conflicting typed declarations can now trigger the metadata warning policy.

### v1.2.0 development milestone

- Reuse per-model exports with an opt-in local cache after fresh artifact
  hashing. Refresh or discard the cache independently of release bundles.
- Compose verified collected bundles with explicit cross-bundle relationships,
  consistent export identities and preserved warning decisions.
- Retain manifest v3, config v2, existing analysis and default generation behavior.

### v1.1.0 development milestone

- Follow recorded relationships with `lineage` and `impact` on collected v1 bundles.
- Explain moves, changed content, package updates, source changes, relationship
  changes, missing evidence and new conflicts with `diff --detailed`.
- Evaluate TOML evidence rules locally and in the composite Action. Keep the
  generation decision and the evidence decision separate.

### v1.0.0 development milestone

- Introduce Config v2 for model subjects, artifact groups, relationships,
  coverage profiles and typed evidence. V2 generation requires `--bundle`.
- Publish portable manifest v3 sets with scoped BOM identifiers, a crosswalk,
  stable evidence hashes and separate policy and coverage decisions.
- Verify moved bundles, compare collected evidence and import legacy output
  sets without inferring missing types or model relationships.
- Default the composite Action to verified bundle outputs. Explicit legacy
  paths continue to use the previous single-format interface.

### v0.14.0 development milestone

- Verify v1 and v2 output sets offline with optional model artifact rehashing.
- Compare generated CycloneDX, SPDX preview or SPDX 3.0.1 BOMs in the same
  format. Distinguish upgrades, additions, removals and lost model evidence.
- Add opt-in local Action baselines, change policies and Step Summary counts.
- Declare the existing referencing library directly for offline schema resolution.

### v0.13.0 development milestone

- Enable independent, opt-in local inspection of selected SafeTensors and GGUF
  headers, root config.json and leading model card YAML in check and generate.
- Preserve declared, parsed and observed claims across all three exporters.
  Warn on disagreements, invalid sources and inspection limits.
- Keep default reads unchanged. Existing artifact hashes and model fields
  remain available when optional metadata cannot be collected.

### v0.12.0 development milestone

- Add optional ordered artifact hashing with `generate --hash-workers 1..4`.
- Bound dependency collection across files. The first file beyond a run
  limit and all later files keep their references but contribute no packages.
  Use `--fail-on DEPENDENCY_RUN_LIMIT_EXCEEDED` to reject incomplete results.
- Stream staged JSON and calculate manifest digests in one pass. Speed up
  recursive filename globs and CycloneDX array uniqueness checks.
- Add PR workload checks and weekly large workload measurements.

### v0.11.0 development milestone

- Generate two or three BOM formats from one collection with repeated
  `--format` and `--output-dir`. Directory runs commit summary and manifest v2.
  Single-format and Action runs retain v1.
- Map compatible SPDX directly from normalized evidence. Parsed packages now
  use `hasEvidence` instead of an inferred `dependsOn`. Document identifiers
  change with the new mapping. The partial preview contract is unchanged.
- Promote declared model fields, explicit PyPI package URLs and distribution
  hashes with matching URLs to standard fields where supported.

### v0.10.0 development milestone

- Add `ai-bom init` for starter TOML and `ai-bom check` for read-only
  preflight with artifact byte estimates, reference counts and grouped warnings.
- Add repeatable `--fail-on CODE` to check and generate. Keep all warnings in
  output when selected codes trigger exit 10.
- Expand command help and shell completion for the new commands and policies.

### v0.9.0 development milestone

- Validate every Action destination before cleanup. Reject overlapping paths,
  model-tree outputs and final symlinks before touching previous results.
- Apply the same checks to CLI failure reports, including missing arguments.
- Separate model, Git, dependency and reference collectors. Share format
  selection and metadata checks between config and CLI generation, with
  shell completion derived from the same registry.
- Refresh locked dependencies, build tools and pinned CI actions.

## v0.8.2

- Update the CI and Action uv toolchain to 0.12.15 and release-tooling CI to Bun 1.4.2.
- Verify compatible SPDX outputs with the independent SPDX Python object model.
- Align security support with 0.8.x and reject future supported-minor documentation drift.

## v0.8.1

- Retain supplier, download location and other unmapped preview properties in
  standard comments alongside extension evidence in spdx-json-3.0.1 output.

## v0.8.0

- Add opt-in spdx-json-3.0.1 Core/Software/AI output with explicit BOM
  authorship and a deterministic timezone-normalized creation timestamp.
  Preserve the spdx-ai preview and retain extra evidence in standard comments.

- Reuse SHA-256-verified SPDX validation resources across cases and distinguish
  network/resource integrity failures from schema and SHACL mapping failures.

- Record the live Marketplace listing and remove outdated registration guidance.
- Promote mutable Action channels using an explicit expected remote object ID;
  reject concurrent changes and update the local tag only after remote success.

## v0.7.1

- Preserve the reviewed Ruff rule baseline while updating Ruff, packaging,
  CodeQL and the PyPI publishing Action.
- Classify documentation roles, reconcile executable contracts, update security
  support and enforce inventory/schema/input/output/version drift checks.
- Add an upstream SPDX JSON Schema/SHACL gate for synthetic reference roundtrips,
  invalid mappings and the explicit nonconformance of current preview outputs.
  This does not upgrade the production exporter to full SPDX conformance.

## v0.7.0

- Add CLI artifact-discovery switches and configurable lower scan/hash budgets
  under fixed safety ceilings; bound directory enumeration to 100,000 entries.
- Warn on sensitive keys in accepted metadata without copying caller keys,
  values, or paths into the warning.
- Generate offline Bash and PowerShell 7 completion from the CLI contract.
- Document caller-owned artifact uploads, maintainer recovery, dependency bot
  ownership, local-only configuration, and the no-telemetry decision.
- Add Action documentation and dependency-policy drift checks and prepare
  Marketplace listing metadata without claiming a live listing.

## v0.6.1

- Resolve explicit relative GitHub Action output paths from the workspace so
  verified summary outputs remain available.
- Reject stale-output cleanup failures before Action execution and prevent old
  failure reports from being accepted as current-run evidence.
- Serialize commits across every shared generated destination, including runs
  that use different manifest paths.
- Scan artifact discovery patterns in one top-down walk and prune subtrees that
  every active pattern excludes.
- Clarify deterministic-output and strict-redaction boundaries and synchronize
  the supported security-fix line with the current release.

## v0.6.0

- Adds bounded Pipenv `Pipfile.lock` specification 6 parsing for exact versions,
  hashes, extras, PEP 508 markers, declared package indexes, Git references,
  remote files, and local paths without dependency resolution or group selection.
- Rejects duplicate JSON keys, unsupported Pipfile specifications, excessive
  JSON nesting, and excessive source, package, or hash records without
  fabricating package evidence.
- Adds a version-pinned compatibility corpus generated by Pipenv 2023.12.1 and
  2026.6.2 and requires both producer outputs in source distributions.
- Adds deterministic property-style coverage for malformed JSON shapes and
  generated package evidence combinations without adding a fuzz dependency.

## v0.5.0

- Adds bounded Poetry 2.x lockfile parsing for exact package versions, markers,
  package source locators or indexes, resolved Git revisions, and per-file
  artifact hashes without dependency resolution, downloads, or local path reads.
- Adds a publication-safe Poetry compatibility corpus for lock versions 2.0 and
  2.1, covering category-era and group-era records, source variants, file hashes,
  and group-marker ambiguity without inferring selected dependency groups.
- Splits requirements, uv, and conda-lock parsing into format-owned modules
  behind the existing dependency-file facade without changing CLI behavior,
  parser budgets, warning semantics, or exported result types.
- Adds a publication-safe compatibility corpus modeled on public conda-lock v1
  fixture shapes, covering legacy field ordering, scalar and environment-variable
  channels, MD5-only and noarch records, multiple target platforms, optional
  categories, and pip wheel or source-distribution entries.
- Requires the compatibility corpus in source distributions so release packaging
  cannot silently drop the evidence used to validate conda-lock support.

## v0.4.0

- Introduces one normalized dependency source boundary for lockfile parsers,
  preserving source locators, package indexes, revisions, and artifact hashes
  without changing explicit config-driven dependency selection.
- Preserves requirements `--hash` and direct-URL fragment hashes plus uv sdist
  and wheel hashes, while malformed evidence fields warn instead of producing
  invented hash claims.
- Bounds artifact hash evidence to 256 distinct records per package.
- Adds bounded, config-explicit conda-lock v1 YAML parsing for Conda and pip
  package entries, preserving declared platforms, matched channels, remote
  locators, and MD5 or SHA-256 artifact hashes without solving environments or
  accessing the network.
- Rejects conda-lock aliases, duplicate mapping keys, excessive nesting,
  oversized files, excessive package arrays, and malformed package evidence
  without fabricating components.

## v0.3.1

- Adds an optional strict-redacted `ai-bom-error-report/v1` hard-failure report
  for CLI and GitHub Action automation without changing existing exit codes or
  successful output manifests.
- Removes stale requested error reports on successful and warning-only runs and
  publishes Action error metadata only after matching the current process exit.
- Adds a low-noise CI regression gate for median runtime and Python allocation
  peaks at 100, 500, and 1,000 explicit components.

## v0.3.0

- Adds an optional producer-owned generation marker protocol that rejects
  active or changed multi-file generations and preserves the previous committed
  output set on failure.
- Exports only the marker's target-root-relative path and SHA-256 digest; the
  opaque producer generation value is never copied into BOM output.

## v0.2.2

- Redacts userinfo credentials from non-HTTP hierarchical URIs, preserves
  declared model release time in SPDX AI preview output, and prevents failed
  Action runs from publishing status fields from an older verified output set.
- Preserves strict-redacted dependency source locators and keeps equal package
  names and versions from distinct uv sources as separate BOM components.
- Preserves previous outputs when generation fails, serializes output-set
  commits with an OS-released lock, restores the previous committed set after
  handled replacement failures, and writes only to validated resolved paths.
- Opens config, dependency, artifact, and Git metadata through a shared
  no-follow descriptor boundary that rejects entry replacement before reads.
- Pins every external GitHub Action to a reviewed commit SHA, aligns CI and
  release jobs on uv 0.11.28, and pins the PEP 517 build backend.
- Bounds package support to Python 3.12-3.14 and validates every supported
  interpreter in the hosted CI matrix.
- Rejects configs over 1 MiB, more than 1,000 declared references, or more than
  256 artifact include/exclude patterns before expensive collection and export.

## v0.2.1

- Separates mutable-channel and exact-release consumer smoke workflows so
  release verification no longer requires temporarily rewriting the `@v0`
  smoke test.
- Enables GitHub immutable releases for future versions and makes release
  verification reject non-immutable post-enforcement tags while retaining an
  explicit legacy exception through `v0.2.0`.
- Restores the canonical Apache License 2.0 text so repository and package
  metadata scanners can identify the declared SPDX license consistently.
- Keeps GitHub Action setup dependencies exactly pinned without duplicating
  their current versions in the verifier, so Dependabot patch updates remain
  independently testable.
- Expands the caller-setup-free GitHub Action smoke to Ubuntu, macOS, and
  Windows hosted runners without fail-fast result suppression.
- Adds a repository security policy backed by GitHub Private Vulnerability
  Reporting, with supported-version and sensitive-reporting guidance.
- Adds weekly and change-triggered Python CodeQL analysis with least-privilege
  result-upload permissions.
- Prevents PyPI project-root `latest` propagation lag from failing exact-version
  release verification while preserving artifact and version checks.
- Adds grouped weekly Dependabot updates for the root uv project and GitHub
  Actions with bounded open pull requests.

## v0.2.0

- Adds synthetic Transformers, PyTorch CUDA, ONNX Runtime, and GGUF compatibility
  fixtures that exercise representative dependency syntax across both exporters.
- Makes the composite GitHub Action prepare pinned Python and uv runtimes,
  disables persistent setup caching, and verifies caller-setup-free execution
  in hosted CI.
- Binds post-release verification to the external smoke run's exact workflow
  commit and immutable Action version reference.
- Parses explicitly declared `uv.lock` and requirements files into normalized
  dependency package components without discovery, resolution, or downloads.
- Adds bounded dependency-file reads and machine-readable warnings for
  unsupported formats, malformed files, skipped entries, and safety limits.

## v0.1.4

- Adds the `spdx-ai` exporter as a partial SPDX 3.0.1 AI Profile preview with
  local contract validation and explicit unavailable-field notes.
- Extends deterministic output regression coverage to both CycloneDX and SPDX
  AI export paths, omits unsupported wall-clock creation timestamps from SPDX
  output, and synchronizes the release documentation.

## v0.1.3

- Adds `ai-bom --version` for installed CLI version checks.
- Discovers `<model-directory>/aibom.toml` when `--config` is omitted.
- Improves the README and PyPI landing-page quickstart for first-time users.
- Documents the mutable `v0` GitHub Action tag for compatible patch updates.
- Rejects artifacts that change while hashing so artifact size and digest
  describe the same stable file snapshot.
- Adds fixed artifact match-count and byte budgets with machine-readable
  warnings for skipped over-budget artifact patterns and files.
- Expands strict redaction with Hugging Face and GCP token shapes plus
  key-aware masking for sensitive config and JSON fields.
- Adds config-only opt-in artifact discovery with bounded default model artifact
  patterns and built-in discovery excludes.

## v0.1.2

- Adds the first PyPI Trusted Publishing release path for package releases.
- Adds a post-release verification script for PyPI, GitHub Release, and external smoke evidence.
- Updates GitHub Actions `uv` setup pins to `astral-sh/setup-uv@v8.3.1`.

## v0.1.1

GitHub Release patch with PyPI publishing still deferred.

- Adds package classifiers, keywords, and project URLs for future PyPI publishing.
- Adds Ruff as the configured lint runner for local and CI validation.
- Preserves CLI config precedence in the GitHub Action when `format` or `warnings` inputs are omitted.
- Uses run-unique default GitHub Action output directories under `RUNNER_TEMP`.
- Rejects duplicate declared reference identities before exporting duplicate CycloneDX `bom-ref` values.
- Excludes optional prompt, eval, and training references from BOM output when their declared paths are unreadable or unsafe.
- Applies recursive artifact exclude globs before hashing, including `.git` and `__pycache__` subtrees selected by broad include patterns.
- Expands strict redaction coverage for common AWS, Slack, GitLab, Google API key, Bearer, and JWT-shaped values.
- Reports blank dataset `license_declared` values as missing license warnings.
- Caps Git metadata reads so oversized packed refs resolve as warnings instead of unbounded reads.
- Stages generated JSON files through destination-local temporary files, writes a generation manifest as the commit marker, and removes stale or partial outputs on generation/write failures.
- Tightens config schema validation for unknown top-level sections and `warning_policy` keys.
- Keeps PyPI publishing deferred until package-registry policy is approved.

## v0.1.0

First public MVP release.

- Adds the `ai-bom generate` CLI for local AI/ML BOM generation.
- Exports CycloneDX JSON 1.7 and validates generated BOMs against the packaged schema.
- Reads explicit `aibom.toml` config files with config schema v1 validation.
- Collects declared model metadata, in-root `MODEL_CARD.md` paths, selected artifact digests, dependency references, dataset references, prompt references, eval references, training references, and local Git commit evidence.
- Emits machine-readable warning reports and JSON summaries.
- Defaults to strict redaction for generated output and terminal errors.
- Rejects unsafe target-root escapes, symlink escapes, overlapping output paths, directory output paths, and invalid artifact globs.
- Provides a composite GitHub Action wrapper around the CLI.

Deferred:

- GitHub Marketplace registration.
- Artifact and lockfile discovery.
- SPDX AI exporter.
