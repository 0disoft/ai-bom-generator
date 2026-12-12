# CI

Status: Maintained guide

## Operational Contract

CI must prove the CLI/action contract with docs checks, fixture tests, exporter
validation, deterministic output checks, and
permission review for the GitHub Action wrapper.

## Owners

Ownership, support, retention, and recovery follow [maintainer policy](maintainer-policy.md).

## Validation

- Required validation names: VALIDATION.md
- Release blocker status: failing check/test/docs validation, nondeterministic fixture output, or action permission drift blocks release.
Current support, retention, platform-enforcement limits, and recovery decisions
are maintained in [maintainer policy](maintainer-policy.md).

## Hosted Workflow

The repository CI workflow lives at `.github/workflows/ci.yml`.

- Runs on pull requests, pushes to `main`, manual dispatch and Mondays at
  03:17 UTC. The Python 3.12 job checks bounded workloads on every run.
  Manual and scheduled runs also measure the full workload set.
- Runner: `ubuntu-latest`.
- Package runtime matrix: Python 3.12, 3.13, and 3.14. The published composite
  Action intentionally provisions Python 3.12 as its managed runtime.
- Component performance: Python 3.12 runs the documented 100, 500, and 1,000
  component median-runtime and traced-allocation regression gate once per CI
  workflow to avoid tripling the benchmark cost across the compatibility matrix.
- Environment manager: `uv`, locked by `uv.lock`.
- Action dependencies use full commit SHAs and version comments. The current values are
  owned by `.github/workflows/*.yml` and `action.yml`.
- Permissions: `contents: read`.
- Managed-runtime smoke: a clean `ubuntu-latest`, `macos-latest`, and
  `windows-latest` matrix checks out the repository and invokes `uses: ./`
  without caller-side Python or uv setup. Fail-fast is disabled so every runner
  reports its own result.

The workflow intentionally does not upload artifacts, write pull request
comments, attach releases, publish packages, or request secrets. Release
publishing is isolated in `.github/workflows/publish-pypi.yml`.

`.github/workflows/clarissimi.yml` uses a read-only, advisory-by-default
`pull_request` gate. On a push to `main`, the workflow matches new first-parent
commits against merged PRs targeting `main`, excluding Clarissimi branches.
Each match gets a separate review draft. The proposal jobs persist checkout
credentials only for their scoped branch push. They never commit to `main`.
The workflow uses the deterministic provider without a provider token.
Set `CLARISSIMI_GATE_MODE=required` to fail the check without a matching
maintainer decision. Blocking merges also requires a repository rule that
requires this check.

To replay a merge without writing to GitHub, dispatch on `main` with
`preview-from` set to the full SHA immediately before the merge. This
replays the advisory check and validates a dry-run draft per matching PR.

For a real contribution, review attribution and claims against the original
diff. Keep the text in `claimEvidenceLinks` consistent with the assessment.
Use the matching Clarissimi CLI's `approve-draft --draft PATH` to record the
approval snapshot before merging. Dispatch with `draft-path` only, then
review the proposed ledger and generated [contributors](../../CONTRIBUTORS.md).
Merge one recognition proposal before generating the next so each proposal
starts from the latest ledger.

## CodeQL Workflow

The repository CodeQL workflow lives at `.github/workflows/codeql.yml`.

- Triggers: pull requests and pushes targeting `main`, plus a weekly scheduled
  scan at `03:23 UTC` on Wednesday.
- Runner: `ubuntu-latest`.
- Language and build mode: Python with `build-mode: none`.
- Action dependencies use full commit SHAs and version comments. The current values are
  owned by `.github/workflows/codeql.yml`.
- Permissions: `contents: read` and `security-events: write` only.

CodeQL result upload is the only reason this workflow receives
`security-events: write`. It does not publish packages, upload generated BOMs,
request secrets, or mutate repository contents.

## Dependency Update Automation

Dependabot version updates are configured in `.github/dependabot.yml`.

- Ecosystems: root `uv` project and GitHub Actions.
- Schedule: weekly on Monday at `04:17 UTC` for Python dependencies and
  `04:27 UTC` for Actions.
- Pull request limit: three open version-update PRs per ecosystem.
- Grouping: one same-major grouped PR per ecosystem; major updates are separate.
- Authority boundary: Dependabot may propose lockfile and Action-reference
  changes through pull requests. It cannot merge, publish, tag, or release.

Renovate owns only explicitly annotated uv and Bun tool-version fields through
the `custom.regex` manager in `renovate.json`. Its native package and Actions
managers are disabled to avoid duplicate Dependabot PRs. New majors require
dashboard approval; no update is automatically merged. The canonical policy is
[dependency and change policy](../engineering/06-dependency-and-change-policy.md).

## PyPI Publish Workflow

The PyPI publish workflow lives at `.github/workflows/publish-pypi.yml`.

- Trigger: strict semver-like tags matching `vMAJOR.MINOR.PATCH`, plus manual
  dispatch for an existing release tag.
- Runner: `ubuntu-latest`.
- Runtime: Python 3.12.
- Environment manager: `uv`, locked by `uv.lock`.
- Action dependencies use full commit SHAs and version comments. The current values are
  owned by `.github/workflows/publish-pypi.yml`.
- Permissions: `contents: read` and job-scoped `id-token: write`.
- GitHub environment: `pypi`.

The publish workflow repeats compilation, lint, tests, build, wheel and
Action verification, CLI smoke and diff checks on Python 3.12 before
uploading distributions from `dist/`. The multi-platform matrix and
performance checks run in CI. It does not use PyPI API token
secrets. Uploads require the PyPI project to have a trusted publisher configured
for this repository, the `publish-pypi.yml` workflow, and the `pypi`
environment.

The workflow refuses to publish when the tag is not strict `vMAJOR.MINOR.PATCH`,
when the tag does not match `pyproject.toml` exactly, or when the version is an
existing GitHub-only tag (`0.1.0` or `0.1.1`).

## CI Validation Steps

| Validation name | CI step |
| --- | --- |
| check | Install locked environment with `uv sync --locked`. |
| check | Compile `src`, `tests`, and `scripts` with `python -m compileall`. |
| lint | Run `ruff check src tests scripts`. |
| test | Run `python -m unittest discover -s tests -v`. |
| check | On Python 3.12, test Bun release tooling and check upstream SPDX compatibility and preview rejection. |
| check | On Python 3.12, check component and workload budgets. Full measurements run on schedule or manual dispatch. |
| check | Build source and wheel distributions with `uv build`, then verify the wheel and required synthetic sdist fixtures. |
| check | Verify the wheel includes runtime schemas, the `ai-bom` console script entry point, and required runtime dependency metadata; installs into an isolated virtual environment without dependency resolution; renders `ai-bom --help` and `ai-bom --version`; and can run an installed-console-script fixture smoke with the locked validation dependencies. |
| smoke | Verify the composite GitHub Action wrapper with clean, warning-only, fail-on-warning, stale-output, and manifest-gated output fixture cases. |
| smoke | Generate a CycloneDX JSON 1.7 BOM, warning report, summary, and generation manifest from `tests/fixtures/complete-project` through the `ai-bom` console script using target-root config discovery. |
| check | Run `git diff --check` for whitespace and diff hygiene. |

Documentation inventory, schema-required fields, versions, formats and Action
input/output names are checked by `tests/test_documentation_contract.py` in the
unit suite. Prose claims still require review; there is no general prose linter.

## Local Reproduction

Run these commands from the repository root:

```powershell
uv sync --locked
uv run --python 3.12 python -m compileall -q src tests scripts
uv run --python 3.12 ruff check src tests scripts
uv run --python 3.12 python -m unittest discover -s tests -v
uv build
uv run --python 3.12 python scripts/verify_wheel.py dist
uv run --python 3.12 python scripts/verify_github_action.py
$out = Join-Path ([System.IO.Path]::GetTempPath()) ("ai-bom-ci-" + [guid]::NewGuid())
New-Item -ItemType Directory -Path $out | Out-Null
uv run --python 3.12 ai-bom generate tests/fixtures/complete-project --format cyclonedx-json-1.7 --output $(Join-Path $out "bom.cdx.json") --warning-report $(Join-Path $out "warnings.json") --summary $(Join-Path $out "summary.json")
git diff --check
```

The Action verifier also rejects external `uses:` entries unless they use a
full lowercase commit SHA followed by a human-readable semver comment. The uv pins in
`.github/workflows/ci.yml` and `.github/workflows/publish-pypi.yml` must match
`action.yml`. Dependabot maintains Action SHA pins and version comments.

## Rollback

If the hosted workflow blocks unrelated work, revert the workflow commit or
disable the CI workflow in GitHub while preserving the local validation commands
in `VALIDATION.md` as the source of truth for manual checks.
