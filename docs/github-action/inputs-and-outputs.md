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

Use [action.yml](../../action.yml) as the executable contract. Paths supplied
by the caller resolve from `GITHUB_WORKSPACE` unless noted otherwise.

- `model-directory` selects the model project and is required.
- `config` selects an explicit TOML file. Leave it empty to discover
  `aibom.toml` at the model root.
- `format` accepts `cyclonedx-json-1.7`, `spdx-ai` (partial preview) and
  `spdx-json-3.0.1` (requires [document metadata](../contracts/spdx-ai.md)).
  Separate formats with commas in bundle mode. Omit to use config or CLI defaults.
- `warnings` overrides the configured warning policy with `allow` or `fail`.
- `redaction` defaults to `strict`. Reserve `off` for controlled private debugging.

### Choose the output mode

- `bundle` defaults to `auto`. This creates a fresh directory under
  `RUNNER_TEMP` unless you provide a legacy destination. You can also select
  a distinct bundle directory outside the model tree.
- `output` sets the legacy BOM path.
- `warning-report` sets the legacy warning JSON path.
- `summary` sets the legacy summary JSON path.
- `manifest` sets the legacy generation manifest path.

Setting any of those four file paths with `bundle: auto` selects compatibility
mode. Omitted destinations then use run-specific temporary paths.
Do not combine those inputs with an explicit bundle directory.

- `error-report` requests separate generation failure diagnostics. It does
  not switch modes. Only the legacy wrapper reserves a default error path.

### Compare and review

- `baseline` takes a separate local bundle directory in bundle mode or a
  same-format BOM file in legacy mode. Do not overlap inputs and outputs.
- `fail-on-change` takes comma-separated change policies and requires a
  baseline. Detailed event policies require a bundle.
- `policy` selects a local TOML evidence rules file for a collected bundle.
- `fail-on-unknown` defaults to `false`. Set it to `true` with a policy to
  block when there is insufficient evidence.
- `report-format` requests an offline `html`, `markdown` or `junit` report
  in bundle mode. [Upload](artifact-upload.md) is a separate caller step.

## Outputs

- `exit-code` gives the final process result. A policy block (10) can leave valid outputs.
  A hard failure may expose only the exit code. The wrapper writes multiline
  `GITHUB_OUTPUT` entries so path values remain data.

### Generation and comparison

- `manifest-path` locates the manifest for the output set.
- `summary-path` locates the machine-readable generation summary.
- `warning-report-path` locates individual findings.
- `bom-path` locates a single export. For multiple exports, use `bom-paths`.
- `format` identifies the exporter for a single BOM.
- `status` records generation. In bundle mode it is the summary's
  `generation` field and can be `success` even if review blocks.
- `warning-count` gives the total findings, including on successful runs.
- `comparison-status` describes the requested baseline comparison.
- `change-count` gives the number of changes on a completed comparison.

### Bundle only

- `bundle-path` locates the verified directory.
- `evidence-id` identifies the normalized evidence.
- `bom-paths` contains JSON records with `subject`, `format` and an absolute `path`.
- `policy-decision` reports generation warning enforcement.
- `evidence-policy-status` reports the optional rule evaluation
  (`allowed`, `unknown` or `blocked`).
- `report-path` points to the requested runner-local review file, including
  when review completes with a policy block.

### Legacy files only

- `completeness-status` comes from the single-file summary. Bundles use
  [coverage](../contracts/summary-v1.md#bundle-summary-v3) and model-specific
  evidence. An empty output here does not mean a model is incomplete.
- `error-report-path` is the reserved diagnostic path.
- `error-code` identifies the failure in a current, schema-checked error report.
- `error-stage` identifies the stage from that same report. Both fields
  require the failed status and an exit code matching the process.

The legacy wrapper validates all five destinations before removing stale
files. Unsafe paths return 20. Failed cleanup returns 70. Summary-derived
values require matching manifest paths, file sizes and SHA-256 digests.

## Review Blockers

- Action permission changes lack least-privilege review.
- Outputs or exit behavior changes without workflow examples.
