# Output and Exit Codes

Status: Maintained guide
Repository Type: cli-tool

## Purpose

Output must separate successful generation, warnings, and hard failures so CI can
act without reading prose.

## Source of Truth

- Product decision: docs/product/02-spec.md
- Command contract: docs/cli/command-contract.md
- Related ADR: docs/adr/0001-initial-architecture-boundaries.md

## Bundle decisions

Generation emits summary v3 to stdout. A committed bundle returns 0 when
allowed and 10 when warning policy blocks. Both are verifiable. Verification
returns 0 on a valid set independently of that decision. Collected bundle
comparison returns diff v2 on success or policy match. Invalid or imported
comparison baselines return 20. Existing hard-failure exit codes remain.

`compose` emits summary v3 and uses the same manifest as bundle generation.
The combined warning policy blocks with 10 if any input blocked. Duplicate
IDs, inconsistent inputs, invalid links or an occupied destination return
20. A successful composition returns 0. With `generate --cache-dir`,
`reused`, `built` and `cache_write_errors` count model exports on stderr.
Cache diagnostics never enter the evidence ID or stdout report.

## Composition preview and provenance

`compose --dry-run` prints `ai-bom-composition/v1` as defined by
`schemas/aibom-composition-v1.schema.json`. The optional comparison is
informational. A normal composition prints summary v3. With `--report`
the separate provenance file contains the preview without a comparison.
Both modes preserve input warning blocks (10), return 0 when allowed
and report invalid plans, pins or conflicting evidence on stderr (20).
A preview does not test destination writability or rehash model files.

## Recollection and statement binding

`ai-bom-recollect/v1` distinguishes `identity_match` from `semantic_match`.
The latter ignores claim source coordinates, derived occurrence IDs and
artifact selection annotations. It retains artifact ownership and paths,
selection group revisions, dependency values, typed claims, origins, states,
relationships, coverage and producer observations. Counts reflect evidence
records, including node revisions. Identity-only differences return 0.
Semantic differences return 10 with added and removed counts by category.
Malformed inputs return 20 and collector failures return 30.

`recorded_generator` and `generator_matches` compare the recorded tool with
the current collector package. A version difference alone does not block.
`config_version` describes the local config. Original config bytes, CLI
overrides and individual collector versions are unavailable in manifest v3.
Evidence equality cannot establish equality of redacted or unrecorded inputs.

`attest` writes `schemas/aibom-statement-v1.schema.json` format.
`ai-bom-statement-check/v1` returns 0 for matching contents and 20 for
invalid input or mismatch. `signature` remains `not-checked`. Even whitespace
changes in the manifest invalidate the binding.

## Release reports and export mapping

`report` writes the requested file on success (0) and blocked review (10).
Invalid bundle input (20) produces no report. Optional review files leave
the `review` JSON contract unchanged.

`inspect --mapping --json` uses `schemas/aibom-mapping-v1.schema.json`
(`ai-bom-mapping/v1`). Rows identify `preserved`, `transformed`, `unsupported`,
`missing` or `mismatch` results without copying raw evidence values.
Mapping gaps are informational (0). Invalid bundle input returns 20.

## Combined review

`review --json` emits `ai-bom-review/v1` per
`schemas/aibom-review-v1.schema.json`. The verification, policy and comparison
sections match the respective standalone JSON reports. Omitted stages are
null. Exit 10 (`blocked`) combines the current generation decision, policy
and change gates with OR. A blocked stage still returns all requested results.
Otherwise exit 0 (`passed`) can include nonblocking changes or unknown rules.
Invalid inputs return 20 (`failed`) with an error and role, without partial
results. Historical generation decisions do not gate the current release.

## Model coverage

`coverage --json` emits `ai-bom-coverage/v1` using
`schemas/aibom-coverage-v1.schema.json`. Exit 0 reports a verified
collection even if fields are missing or generation warnings blocked.
Invalid or imported bundles return 20. The percentage is satisfied
model/field pairs divided by required pairs, rounded to two decimals.
With no profile, status is `not-assessed`, required and percentage are
null and the counts describe existing fields only. Use `--by-subject`
to populate subjects. A recorded incomplete index appears separately
in `incomplete_shards`. Null shard status means no usable index result.

## Extended analysis in v1.7

Successful or blocked detailed comparisons with `--impact` use
`ai-bom-diff-detailed/v2`. Each entry in `impact.models` contains the
model ID and paths with zero-based indexes into `changes`. Each path names
the snapshot, nodes and relationship types in consumer traversal order.
The changed model itself and one-hop consumers are direct. A direct path
takes precedence when aggregating scope. `impact.unattributed` lists
change indexes without an explicit model path.

V2 policies and `--explain` return `ai-bom-policy/v2`. V2 counts reflect
rule/model decisions. A skipped decision is nonblocking. An explained
v1 policy keeps its per-target rows and original decisions. A review
embedding either extended report uses `ai-bom-review/v2`. See
`schemas/aibom-{diff-detailed,policy-report,review}-v2.schema.json`.
Existing invocations retain v1 reports. Invalid inputs return 20 and may
use the v1 failure envelope before a policy version is established.

## Analysis reports

`--json` emits `ai-bom-lineage/v1`, `ai-bom-impact/v1`,
`ai-bom-diff-detailed/v1` or `ai-bom-policy/v1`. The corresponding schemas
are in `schemas/aibom-{lineage,impact,diff-detailed,policy-report}-v1.schema.json`.
Queries return 0 on success. Detailed comparison returns 10 on a policy
match and 0 otherwise. Policy returns 0 for allowed or unknown, and 10
for blocked. With `--fail-on-unknown` any unknown result blocks the overall
decision while retaining the individual unknown outcomes. Invalid inputs,
unknown query IDs and failed verification return 20 with an error and role.

## Verification and comparison

`verify --json` and `diff --json` write versioned reports
(`ai-bom-verify/v1`, `ai-bom-diff/v1`) with status and exit_code.
Verification success (0) reports files, formats and artifacts_checked.
Comparison reports changes and counts for added, removed, changed, updated
and lost. Status is unchanged or changed (0), or blocked (10) when a selected
policy matches. Failed review (20) reports an error code and role. Examples
include MISSING_FILE, SIZE_MISMATCH, HASH_MISMATCH, UNSAFE_PATH and
FORMAT_MISMATCH. A generation warning exit recorded in a valid summary
does not cause verification to fail.

## Multi-format runs

Directory generation writes a [v2 summary](../contracts/summary-v1.md#directory-summary-v2)
and a [v2 manifest](../contracts/output-manifest-v1.md#directory-manifest-v2).
Warnings and exit codes apply once to the entire run. The generation examples
for stdout summaries and explicit file paths below apply to single-format runs.

## Preflight

`check --json` emits one JSON object on stdout. Completed checks use
`schemas/aibom-check-v1.schema.json` for legacy projects and v2 for graph
projects. With `--explain`, both use `schemas/aibom-check-v3.schema.json`
and include `explanation.models`, `unlinked_references` and
`overlapping_patterns`. Legacy inputs use the synthetic root model and
positional reference IDs. The explained model count includes all subjects. The status is `ready` or
`ready-with-warnings` on exit 0 and `failed` on warning-policy exit 10.
`warnings_by_code` counts all warnings. Reference counts describe collected
references, including declarations that do not identify local files.
`estimated_hash_bytes` sums distinct selected files after limits and excludes.
`artifacts_hashed` and `bom_validated` are always false.
Hard failures use the existing `ai-bom-error-report/v1` envelope on stdout
and a redacted diagnostic on stderr. No output manifest is produced.

## Draft Exit Categories

- success: BOM generated with no warnings.
- success-with-warnings: BOM generated, but metadata is incomplete or ambiguous.
- invalid-input: target directory, config, or flags are invalid.
- collector-failure: evidence could not be collected or hashed.
- exporter-failure: selected BOM output could not be produced or validated.
- internal-error: unexpected implementation failure.

## Proposed Numeric Codes

- `0`: generation succeeded. Warnings may be present when warning policy allows them.
- `10`: warning policy failed.
- `20`: invalid input.
- `30`: collector failure.
- `40`: exporter failure.
- `70`: internal error.

Argument parsing failures, including missing required flags and invalid choices,
must use `20` rather than argparse's default process status.

`ai-bom --version` writes the installed `ai-bom-generator` package version to
stdout, writes nothing to stderr, and exits with `0`.

`success-with-warnings` should be a JSON summary status rather than a distinct
process code when `--warnings allow` is active.

## JSON Summary Fields

When `--summary -` is used, the same JSON summary object is written to stdout
while BOM and warning-report outputs are still written to their explicit paths.
Requested JSON files are staged in destination-local temporary files before
final replacement. Generation failures before commit preserve the previous
output set. The commit phase is serialized by stable locks adjacent to every
generated destination. The dot-prefixed coordination lock files persist outside the
manifest as coordination state and contain no collected evidence. If final
replacement raises a handled error, the writer restores the previous
files and removes the current run's staged temporary files before returning an
internal error.
The generation manifest is replaced last. Consumers that need transaction-level
confidence should treat BOM, warning-report, and summary files as current only
when the manifest exists with `schema_version` `ai-bom-output-manifest/v1`,
`status` `committed`, and matching path, size, and SHA-256 entries for the
expected output files.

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

Supported BOM formats are `cyclonedx-json-1.7` and `spdx-ai`. The SPDX output
is JSON-LD-shaped and validates against the local
`aibom-spdx-ai-preview.schema.json` contract before files are committed.

## Generation Manifest Fields

- `schema_version`
- `generation_id`
- `status`
- `files[].role`
- `files[].path`
- `files[].sha256`
- `files[].size_bytes`

## Hard-Failure Report Fields

When `--error-report <path>` is provided, exit codes `20`, `30`, `40`, and `70`
write a separate JSON object validated by
`schemas/aibom-error-report-v1.schema.json`:

- `schema_version`: `ai-bom-error-report/v1`
- `tool.name`
- `tool.version`
- `status`: `failed`
- `error.code`: `INVALID_INPUT`, `COLLECTOR_FAILURE`, `EXPORTER_FAILURE`, or
  `INTERNAL_ERROR`
- `error.stage`
- `error.message`
- `exit_code`

Every field is strict-redacted even when `--redaction off` was requested.
Success and warning-policy exit code `10` do not fabricate failure reports and
remove a stale requested report before generation.

## Review Blockers

- A command changes without updating help, examples, output, and exit-code expectations.
- JSON output exposes generated or existing file contents.
- Runtime compatibility changes without smoke validation.
