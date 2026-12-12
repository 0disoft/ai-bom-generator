# Release

Status: Maintained guide

## Operational Contract

Release policy must cover CLI package publishing, GitHub Action tag behavior,
documentation updates, exporter compatibility, fixture evidence, and how users
are told about warning or output contract changes.

Before publishing, check the license, security policy, complete and sparse
fixtures, redaction fixtures, exporter validation and rollback instructions.
Keep the product's scope and limitations visible in the project overview.

The first public MVP release is `v0.1.0`. Releases through `v0.2.0` predate
GitHub's repository-level immutable-release enforcement and are preserved by
project policy. Repository-level enforcement is now enabled, so releases after
`v0.2.0` must report `isImmutable: true` and receive GitHub's tag, asset, and
attestation protections. Exact semver tags may be used directly as GitHub Action
refs. For 1.x consumers, `@v1` tracks a verified compatible release. Never
move `@v0` across the major boundary. The [v1.9.0 notes](../releases/v1.9.0.md)
cover migration from the previous public 0.x release.
GitHub Marketplace registration remains a separate publication step. Generated
artifact upload is caller-owned and opt-in under the Action upload guide.

PyPI package metadata is maintained in `pyproject.toml` with classifiers,
keywords, and project URLs. Package distributions must validate their README
rendering and wheel contents before upload.

Each release must have reviewed notes at `docs/releases/v<version>.md` with
Highlights, Compatibility, and Rollback sections. Workspace release automation
reads the version from `pyproject.toml`, rejects loose or prerelease versions,
and consumes that exact notes file instead of embedding release prose in a
version-specific script.

Repository-owned Bun entry points are `tools/release/release.ts`,
`tools/release/verify.ts`, and `tools/release/promote.ts`. Promotion reruns exact
release verification before changing the mutable `v<major>` tag. Completed
releases are safe to recheck; a GitHub-only or PyPI-only partial state fails
closed for operator review.

`tools/release/check-metadata.ts` requires `pyproject.toml`, the editable root
package in `uv.lock`, the first CHANGELOG release, every exact README Action
reference, and `docs/releases/v<version>.md` to agree on one strict version.
`tools/release/stage-metadata.ts` stages exactly those five reviewed surfaces,
and `tools/release/commit-metadata.ts` refuses partial or mixed commits while
deriving the commit message from that version. New-release creation reruns the
same metadata validation before calling GitHub.

`tools/release/update-smoke.ts` validates and updates the sibling consumer
repository's one exact Action reference from the current package version.
`tools/release/commit-smoke.ts` refuses commits unless that workflow is the only
staged file and actionlint accepts it. Version-specific smoke updater and commit
scripts are not used.

## PyPI Publishing Policy

PyPI publishing is approved for strict semver releases after the package registry setup
is complete. Do not reuse a GitHub-only tag for a first package upload.

PyPI uploads must use PyPI Trusted Publishing from a GitHub Actions workflow.
Do not commit, document, or rely on long-lived PyPI API tokens for normal
publishing. Before an upload, the maintainer must:

- create or claim the PyPI project ownership for `ai-bom-generator`;
- configure the matching PyPI trusted publisher for this GitHub repository and
  release workflow;
- recheck package and version availability immediately before publish;
- run the full `VALIDATION.md` check set, including wheel verification and the
  GitHub Action wrapper smoke;
- confirm an external repository smoke has passed against the latest immutable
  GitHub Action tag;
- publish from a new immutable semver tag and mark rollback guidance in the GitHub Release
  notes if the package is broken.

The publish workflow is `.github/workflows/publish-pypi.yml`. It runs
on strict `vMAJOR.MINOR.PATCH` tags and manual dispatch for an existing tag,
uses the GitHub `pypi` environment, requests job-scoped `id-token: write`, and
publishes with PyPI Trusted Publishing. The workflow rebuilds distributions and
re-runs compile, lint, unit/contract tests, wheel verification, GitHub Action
wrapper smoke, CLI fixture smoke, and diff hygiene before upload.

The workflow intentionally rejects `v0.1.0` and `v0.1.1` because those tags were
created as GitHub-only releases. Future PyPI uploads must use a strict semver tag whose
version exactly matches `pyproject.toml` and has not already been published.

## Post-Release Verification

After a package release, verify the registry, GitHub Release, publish workflow,
external action smoke, and installed console script from the repository root:

```powershell
$env:RELEASE_VERSION = "1.9.0"
$env:PUBLISH_RUN_ID = "<successful-publish-run-id>"
$env:SMOKE_RUN_ID = "<successful-exact-version-action-smoke-run-id>"
uv run --python 3.12 python scripts/verify_release.py --version $env:RELEASE_VERSION --publish-run-id $env:PUBLISH_RUN_ID --smoke-run-id $env:SMOKE_RUN_ID
```

Set `PUBLISH_RUN_ID` to the successful `Publish PyPI` workflow run for the
matching exact release tag. Do not reuse an older release's run id.
Set `SMOKE_RUN_ID` to the external smoke run that used that same exact version
Action tag. A successful run against `main`, a mutable major tag, another version, or
multiple refs is rejected.

The external `AI-BOM Release Smoke` workflow pins an exact release.
The separate `AI-BOM Smoke` workflow still exercises `@v0` and cannot
verify the `@v1` channel. Check the actual workflow ref before citing a run.

The script checks:

- PyPI project JSON identifies `ai-bom-generator`, and the exact-version JSON
  identifies the requested release even if project-root `latest` metadata is
  still propagating;
- the published version includes both wheel and source distributions;
- `uv run --python 3.12 --with ai-bom-generator==<version> ai-bom --help`
  succeeds outside the source tree;
- the GitHub Release for `v<version>` exists and is not draft or prerelease;
- releases after the explicit pre-enforcement set through `v0.2.0` report
  GitHub-enforced immutability;
- the provided PyPI publish workflow run completed successfully against the
  matching release tag;
- the selected external smoke workflow in
  `0disoft/ai-bom-generator-action-smoke` completed successfully and its
  workflow at the run's exact commit uses only the matching exact-version Action
  ref.

## Mutable Action Tag

The release tooling derives the channel from the package major version.
For example, v1.9.0 belongs to `v1`. Keep exact release tags immutable.

1. Confirm source CI, exact release publication, PyPI installation and the
   external exact-version Action smoke all passed.
2. Run `bun tools/release/promote.ts --apply` from the matching release
   checkout. It rechecks the release, updates the major ref with a lease
   and checks the remote target.
3. Compare `git ls-remote origin refs/tags/v1 refs/tags/v1.9.0` for this
   release. Run a consumer workflow pinned to the promoted channel before
   claiming channel-level smoke coverage.

Only strict `vMAJOR.MINOR.PATCH` tag pushes trigger package publication.
A channel update alone does not publish to PyPI.

## Owners

Ownership, support, retention, and recovery follow [maintainer policy](maintainer-policy.md).

## Validation

- Required validation names: VALIDATION.md
- Release blocker status: contract drift, missing fixture evidence, invalid exporter output, or action permission drift blocks release.
- Versioning follows immutable semver releases and a separate compatible
  Action channel for each major version.
- Rollback: mark a broken GitHub Release in release notes, then publish a patch
  tag after validation. Do not retarget or delete an existing immutable release
  tag.
- Marketplace publication remains separate from listing preparation; see
  `docs/github-action/marketplace.md`. Escalation and best-effort release cadence
  follow the maintained support policy, not an unassigned future decision.
