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

After generation the wrapper runs one local `review` process. It checks the
summary, evidence IDs and combined exit status before exposing bundle paths.
The step summary can show up to 50 blocked or unknown rule/model decisions
with reason codes. Use the CLI for full paths and source locations.

Bundle review includes model changes, impact and policy decisions in the
step summary. Set `report-format` to `html`, `markdown` or `junit` to expose
a local `report-path` under `RUNNER_TEMP` even when review blocks the release.
For a follow-up step, check that `report-path` is present even when using
`always()` to handle blocked reviews. The Action
does not upload it or post comments. Single-file mode rejects `report-format`.

Set `policy` to a local TOML file to evaluate the verified bundle. The
optional baseline also supplies prior relationships. Set `fail-on-unknown`
to `true` to require conclusive evidence. A blocked rule returns 10 and
preserves the generation decision. Detailed event names in `fail-on-change`
automatically select detailed comparison. These options require bundle mode.

For mode-specific values, see [inputs and outputs](inputs-and-outputs.md).

## Shared runtime and legacy destinations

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
- In legacy mode the wrapper puts omitted destinations under a run-unique
  directory in `RUNNER_TEMP`. It reserves a separate path for an error report.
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
- Pin an exact release such as `@v1.9.0` for reproducibility. The mutable
  `@v1` channel follows verified compatible releases. Keep `@v0` separate.
  See [release operations](../ops/release.md) and [Marketplace](marketplace.md).

## Legacy baseline comparison

The optional `baseline` is a local single BOM file. Validate policies and
protect the baseline against output cleanup before generation. Run diff
after generation exits 0 or 10 and the generated summary is verified.
An invalid comparison returns 20. A change policy match returns 10 while
preserving generation outputs and their original status. Check
`comparison-status` separately from `status`. The Step Summary contains
aggregate counts only. No extra permissions, API calls or downloads are
required for comparison. Remove both comparison inputs to disable the gate.

## Permission Policy

Generation uses read-only repository contents and requires no caller secrets.
The caller controls [artifact retention](artifact-upload.md). The composite
Action does not publish packages, attach releases or post comments.

## Review Blockers

- Action permission changes lack least-privilege review.
- Outputs or exit behavior changes without workflow examples.
