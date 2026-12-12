# JSON Summary Contracts

Status: Accepted contract

## Purpose

The JSON summary is the automation surface for local CLI and GitHub Action runs.
It should let CI decide whether a run generated an artifact, produced warnings,
or failed without scraping terminal prose.

Select the contract by output mode, independently of the input config.

| Generation mode | Public schema |
| --- | --- |
| Portable bundle and default Action | [v3](../../schemas/aibom-summary-v3.schema.json) · [bundle details](#bundle-summary-v3) |
| Legacy `--output-dir` | [v2](../../schemas/aibom-summary-v2.schema.json) |
| Individual output files | [v1](../../schemas/aibom-summary-v1.schema.json) |

The following fields describe the single-file v1 contract.

## Fields

- `schema_version`
- `tool.name`
- `tool.version`
- `status`
- `format`
- `bom_path`
- `warning_report_path`
- `hash_algorithm`
- `artifact_count`
- `warning_count`
- `completeness_status`
- `warnings`
- `elapsed_ms`
- `exit_code`

## Privacy Rules

- Do not embed full model-card, prompt, eval, dataset, dependency, or model file contents.
- In strict mode, do not emit unredacted token-bearing URLs, private key blocks, credentialed
  Git remotes, provider token shapes, or values attached to sensitive key names.
- Explicit `--redaction off` permits unredacted generated summaries; terminal
  diagnostics and hard-failure reports remain strictly redacted.
- Prefer relative paths when they preserve enough source context.

## Status Values

- `success`
- `success-with-warnings`
- `failed`

## Directory summary v2

`schemas/aibom-summary-v2.schema.json` defines the directory summary.
`schema_version` is `"2"`. A `bom_paths` map keyed by the requested format
names replaces the single `format` and `bom_path` pair. Other fields keep
their v1 semantics. Counts describe the shared collection exactly once.

## Review Blockers

- A summary field changes without updating CLI, Action, and fixture contracts.
- The summary becomes the only place where warnings are emitted.
- The summary treats missing evidence as collected evidence.

## Bundle summary v3

See `schemas/aibom-summary-v3.schema.json`. Generation reports success or
imported. The policy decision is allowed, blocked or not-assessed. Matched
warning codes explain blocking. With no coverage profile the coverage status
is not-assessed. A profile selects fields for each model and reports required,
satisfied, unknown and conflicted counts. Redacted and unavailable evidence
does not satisfy a requirement. Coverage is descriptive and independent of
warning enforcement. The summary never infers regulatory compliance.

Every warning in a bundle has a deterministic `warning_id`. The summary
lists `matched_warning_ids` so CI can show exactly which published records
caused a policy decision. Missing profile fields receive an assessed claim
with status `unavailable`, which counts as unknown. Imported sets keep the
previous run identifier as `legacy_generation_id` outside the evidence hash.
