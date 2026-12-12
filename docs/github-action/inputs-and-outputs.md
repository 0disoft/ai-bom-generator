# Inputs and Outputs

Status: Accepted contract
Repository Type: github-action

## Purpose

Inputs and outputs must mirror the CLI contract closely enough that local and CI
behavior stay comparable.

## Source of Truth

- Product decision: docs/product/02-spec.md
- Action contract: docs/github-action/action-contract.md
- Technical owner: [maintainer policy](../ops/maintainer-policy.md).
- Related ADR: docs/adr/0001-initial-architecture-boundaries.md

## Inputs

- `report-format`: optional `html`, `markdown` or `junit` in bundle mode. No upload is performed.

- `policy` — optional local TOML rule path in bundle mode, relative to the workspace or absolute.
- `fail-on-unknown` — default `false`. Set to `true` with a policy to block insufficient evidence.

- `bundle` — defaults to `auto`, a fresh runner directory. Supply a workspace-relative or absolute directory for a portable bundle. Explicit legacy file paths select compatibility mode with auto. Use comma-separated formats and a directory baseline in bundle mode.

The `format` input also accepts `spdx-json-3.0.1`; supply explicit authorship
and creation time through the caller's `aibom.toml` as described in
[the SPDX contract](../contracts/spdx-ai.md). The Action adds no new input;
the timestamp CLI override is available when invoking the CLI directly.

- `model-directory`: required path to the model project directory.
- `baseline`: optional local BOM of the same format. Relative paths start at
  GITHUB_WORKSPACE. Keep this file distinct from every generated destination.
- `fail-on-change`: comma-separated policies from the CLI diff contract.
  Requires a baseline. A match returns 10 after generation.
- `config`: optional config path. Empty means the action omits `--config`, so
  the CLI may discover `<model-directory>/aibom.toml`.
- `format`: selected exporter. The Action wrapper must mirror the CLI's accepted
  values: `cyclonedx-json-1.7` and the partial `spdx-ai` preview.
- `output`: output path for generated BOM. Empty defaults under `RUNNER_TEMP`.
- `warning-report`: output path for warning report. Empty defaults under
  `RUNNER_TEMP`.
- `summary`: output path for JSON summary. Empty defaults under `RUNNER_TEMP`.
- `manifest`: output path for the generation manifest. Empty defaults under
  `RUNNER_TEMP`.
- `error-report`: output path for the optional hard-failure report. Empty
  defaults under the same run-unique `RUNNER_TEMP` directory.
  Explicit relative output and report paths resolve from `GITHUB_WORKSPACE`.
- `warnings`: warning policy. The Action wrapper must mirror the CLI's accepted
  values: `allow` and `fail`.
- `redaction`: redaction mode. The Action wrapper must mirror the CLI's accepted
  values: `strict` and `off`. The explicit `off` value permits unredacted
  generated artifacts and is intended only for controlled local debugging.

Artifact upload is owned by an explicit caller step; see [upload guide](artifact-upload.md).
The wrapper never uploads automatically or changes CLI semantics.

## Outputs

- `report-path`: absolute runner-local review file when requested, including for blocked releases.

- `evidence-policy-status` — optional rule decision of allowed, unknown, blocked or failed.

- `bundle-path` — verified directory, suitable for uploading as one artifact.
- `evidence-id` — canonical graph, claims and observations digest.
- `bom-paths` — JSON list with subject, format and absolute path per export.
- `policy-decision` — generation warning decision, separate from baseline comparison.

- `bom-path`
- `warning-report-path`
- `summary-path`
- `manifest-path`
- `error-report-path`
- `error-code`: stable code from a schema-checked current-run failure report.
- `error-stage`: stage from a schema-checked current-run failure report.
- `warning-count`
- `status`: JSON summary run status, such as `success`, `success-with-warnings`,
  or `failed`.
- `completeness-status`: JSON summary evidence completeness status, such as
  `complete`, `partial`, or `empty`.
- `format`
- `comparison-status`: unchanged, changed, blocked or failed when comparing.
- `change-count`: total changes on a completed comparison.
- `exit-code`

The wrapper writes GitHub outputs with the multiline `GITHUB_OUTPUT` form so
path-like values remain output data even when they contain line breaks.
The wrapper publishes summary-derived outputs only after the generation manifest
exists and its path, size, and SHA-256 entries match the BOM, warning-report,
and summary files from the same run.
Failure-derived outputs are published only when the error report has
`schema_version` `ai-bom-error-report/v1`, status `failed`, and an `exit_code`
matching the CLI process status.
Use dedicated output paths outside the model tree. The wrapper validates all
five destinations before cleanup. Unsafe paths stop generation with exit code
20 and only `exit-code` is published. After validation, existing output files
are removed even if generation subsequently fails.
If any requested stale output cannot be removed before invocation, the wrapper
returns exit code 70 without invoking the CLI or accepting that stale file as
current-run evidence.

## Review Blockers

- Action permission changes lack least-privilege review.
- Outputs or exit behavior changes without workflow examples.
