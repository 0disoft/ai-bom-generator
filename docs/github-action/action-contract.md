# Action Contract

Status: Maintained guide
Repository Type: github-action

## Repository Type Contract

This repository type owns action inputs, outputs, permissions, token handling, and runner compatibility.

## Source of Truth

- Product decision: GitHub Action wraps the CLI for CI generation and validation of AI-BOM artifacts.
- Related ADR: docs/adr/0001-initial-architecture-boundaries.md

## Bundle mode in v1

The composite metadata defaults `bundle` to `auto`. With no explicit legacy
output paths this selects a run-unique directory under RUNNER_TEMP. Set
`bundle` to a distinct directory to retain the entire verified set. A bundle
baseline must be a separate local directory. The wrapper verifies the newly
generated summary and evidence ID before exposing paths. A blocked warning
policy still publishes a valid set and returns 10. Only a single export
populates `bom-path`. Multi-export consumers read `bom-paths`.

Version 1.5 runs one local `review` process after bundle generation. The
wrapper checks the verified summary, evidence IDs and combined exit status
before exposing paths. Action inputs, outputs and permissions stay unchanged.

Version 1.7 accepts a v2 rules file through the existing policy input.
When a step summary is available, bundle review lists up to 50 blocked
or unknown rule/model decisions with reason codes. Detailed comparisons
also include the affected model count. Use the CLI for full paths and
source locations. The Action exposes no new inputs or outputs.

Bundle review includes model changes, impact and policy decisions in the
step summary. Set `report-format` to `html`, `markdown` or `junit` to expose
a local `report-path` under `RUNNER_TEMP` even when review blocks the release.
Use a subsequent step with `if: always()` to retain that file. The Action
does not upload it or post comments. Single-file mode rejects `report-format`.

Set `policy` to a local TOML file to evaluate the verified bundle. The
optional baseline also supplies prior relationships. Set `fail-on-unknown`
to `true` to require conclusive evidence. A blocked rule returns 10 and
preserves the generation decision. Detailed event names in `fail-on-change`
automatically select detailed comparison. These options require bundle mode.

The file-based decisions below apply to explicit legacy destinations.

## Required Decisions

- GitHub Action ownership boundary: invoke the local CLI through the packaged
  action checkout, expose outputs, and do not perform registry publication or
  compliance approval.
- GitHub Action public contract: inputs cover model directory, config path,
  output format, output paths, generation manifest path, optional hard-failure
  report path, warning policy, and redaction mode.
- GitHub Action config precedence: `format` and `warnings` inputs are optional
  overrides. When omitted, the action must not pass the corresponding CLI flag,
  so the CLI uses discovered or explicit config values and executable defaults.
  When `config` is omitted, the action must not pass `--config`, so CLI
  target-root config discovery remains in one place.
- GitHub Action default output paths: when output paths are omitted, the action
  writes BOM, warning report, summary, generation manifest, and reserved error
  report paths under a run-unique directory in `RUNNER_TEMP` and exposes those paths as action
  outputs.
- GitHub Action explicit output paths: relative BOM, warning-report, summary,
  manifest, and error-report paths resolve from `GITHUB_WORKSPACE` before the
  CLI is invoked and before manifest path verification.
- Before cleanup, validate the model root and all five destinations together.
  Reject model-tree paths, leaf symlinks and overlapping destinations with
  exit code 20. An existing output directory retains cleanup exit code 70.
  Preflight failures expose only the exit code and leave prior files intact.
- GitHub Action summary output safety: the action must remove stale generated
  output files before invoking the CLI and must publish summary-derived outputs
  only when the generation manifest matches the current BOM, warning-report, and
  summary files by path, size, and SHA-256 digest.
- GitHub Action failure output safety: the action publishes `error-code` and
  `error-stage` only from a current-run error report whose schema, failed
  status, and exit code match the CLI process result.
- GitHub Action stale-output safety: failure to remove any requested stale
  generated output stops the wrapper before invoking the CLI, returns internal
  error exit code 70, and does not trust the unreadable or undeletable file as
  current-run evidence.
- GitHub Action runtime setup: the composite action prepares Python 3.12 and
  pinned uv as declared in `action.yml`, with setup-uv's GitHub cache disabled. It runs the
  action checkout through `uv run --project --locked` and forces both the
  action environment and uv download cache under `RUNNER_TEMP`.
- GitHub Action network boundary: managed setup may download the pinned Python
  and uv toolchains plus dependencies from the action's own lockfile. The
  collector and exporters do not perform network requests, resolve the caller
  project's dependencies, or upload generated evidence.
- GitHub Action validation evidence: workflow fixtures must cover clean output,
  warning output, failure output, and a clean hosted runner with no caller-side
  Python or uv setup step.
- GitHub Action release or rollout policy: exact semver tags for public
  releases, GitHub-enforced immutable releases after `v0.2.0`, and mutable `v0`
  for the latest compatible 0.x action release after external smoke
  verification; Marketplace registration is deferred.
- GitHub Action compatibility and migration policy: compatible 0.x releases
  preserve the input/output contract; breaking action contract changes require
  a new documented release decision.

## Baseline comparison

The optional `baseline` is a local single BOM file. Validate policies and
protect the baseline against output cleanup before generation. Run diff
after generation exits 0 or 10 and the generated summary is verified.
An invalid comparison returns 20. A change policy match returns 10 while
preserving generation outputs and their original status. Check
`comparison-status` separately from `status`. The Step Summary contains
aggregate counts only. No extra permissions, API calls or downloads are
required for comparison. Remove both comparison inputs to disable the gate.

## Permission Policy

Default permissions should be read-only. Artifact upload, release attachment, or PR commenting must be explicit future decisions.
The default action path should not require secrets. Uploading artifacts, writing
comments, attaching releases, or publishing packages must remain opt-in future
contracts with least-privilege review.

## Review Blockers

- Action permission changes lack least-privilege review.
- Outputs or exit behavior changes without workflow examples.
