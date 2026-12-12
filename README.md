# AI-BOM Generator

[![PyPI](https://img.shields.io/pypi/v/ai-bom-generator.svg)](https://pypi.org/project/ai-bom-generator/)
[![CI](https://github.com/0disoft/ai-bom-generator/actions/workflows/ci.yml/badge.svg)](https://github.com/0disoft/ai-bom-generator/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/0disoft/ai-bom-generator)](https://github.com/0disoft/ai-bom-generator/releases)
[![License](https://img.shields.io/pypi/l/ai-bom-generator.svg)](LICENSE)

Generate a **bill of materials for a local AI/ML project**, then check what
changed between model releases. Use the Python CLI on your machine or the
[GitHub Action](#github-action) in CI.

AI-BOM Generator hashes model files and records evidence about dependencies,
datasets, training code, prompts and evaluations. A portable bundle keeps the
evidence graph alongside the exported BOMs, so you can trace which models
depend on a changed artifact and review the results offline.

[Quickstart](#quickstart) · [Your own project](#use-your-own-project) · [Export formats](#export-formats) · [Release checks](#release-checks) · [Documentation](#documentation)

## Install

Use Python **3.12–3.14** in a virtual environment. The package is
`ai-bom-generator` and the command is `ai-bom`.

```sh
python -m pip install ai-bom-generator
ai-bom --version
```

With uv, use `uv tool install ai-bom-generator`. To work from a source
checkout, run `uv sync --locked` and prefix CLI commands with `uv run --locked`.

## Quickstart

Run this in an empty directory using Bash. The example uses a small text file
as a stand-in for model weights. No model download or GPU is needed.

```bash
mkdir demo
printf 'demo weights\n' > demo/weights.bin
cat > demo/aibom.toml <<'TOML'
schema_version = "2.1"

[[models]]
id = "demo"
name = "Demo"
version = "1.0"

[[artifacts]]
id = "weights"
owner = "demo"
include = ["weights.bin"]
TOML

ai-bom check demo --explain
ai-bom generate demo --bundle demo.aibom
ai-bom verify demo.aibom --model-directory demo
ai-bom report demo.aibom --output demo.html
```

Open **`demo.html`** locally to explore the evidence. The preflight should
find one artifact and zero warnings. Verification checks the bundle's files
and rehashes the original artifact because you supplied `--model-directory`.

| Inside `demo.aibom/` | What to look for |
| --- | --- |
| `exports/demo/bom.cdx.json` | The CycloneDX BOM for the model named by ID `demo` |
| `evidence/graph.json` | Model IDs and relationships for lineage and impact queries |
| `reports/summary.json` | Evidence ID, exports, coverage and warning policy decision |
| `reports/warnings.json` | Individual findings to investigate |
| `manifest.json` | File digests used by `verify` |

Keep the [whole bundle](docs/contracts/output-manifest-v1.md#portable-bundle-v3)
for later comparisons. Each generation needs a fresh directory outside the
model project. The HTML report can be shared separately after review.

### See a change block a release

Continue in the same directory. Change only the **demo** file, generate a
second bundle and compare it with the first.

```bash
printf 'new weights\n' > demo/weights.bin
ai-bom generate demo --bundle next.aibom
ai-bom review next.aibom --baseline demo.aibom --detailed --impact --fail-on-change artifact --json
```

The last command **intentionally exits with code 10**. Look for
`content-changed` and the before/after SHA-256 digests in the JSON. Omit
`--fail-on-change artifact` to inspect the same change without blocking on it.

## Use your own project

Run from the parent of your model directory. If you already have an
`aibom.toml`, skip initialization. The CLI looks for this file directly in
the model directory. Use `--config` to select another file.

```bash
ai-bom init ./model --v2 --output ./model/aibom.toml
```

Review the generated file before collecting evidence. Check which files are
selected, give each model a stable ID and declare the metadata you want to
publish. For several models, preview `ai-bom init ./model --v2 --multi-model`
and check ownership of shared files and shards.

```bash
ai-bom check ./model --explain
ai-bom generate ./model --bundle ./release.aibom
ai-bom verify ./release.aibom --model-directory ./model
```

`check` estimates hashing work and reports overlapping selections without
hashing weights. `generate` hashes the selected files and validates exports.

- **Model metadata.** [Config 2.1](docs/contracts/config-v1.md#per-model-sources-in-config-21)
  supports separate model cards, local JSON configs and Safetensors shard
  indexes per model. An index does not add files to your selection.
- **Dependencies.** Declare [lockfiles](docs/contracts/config-v1.md#dependency-lockfiles)
  for pip requirements, uv, Poetry, Pipenv or conda-lock. Parsing is local.
  Set `parse = false` to record only the file.
- **Existing v1 configs.** Keep using the original or run
  `ai-bom migrate config ./model/aibom.toml --output ./model/release.toml`
  and try the result with `--config ./model/release.toml`.

## Export formats

| `--format` | Output |
| --- | --- |
| `cyclonedx-json-1.7` | CycloneDX 1.7 JSON, the default |
| `spdx-json-3.0.1` | SPDX 3.0.1 Core, Software and AI mapping with explicit document metadata |
| `spdx-ai` | Partial SPDX AI Profile preview |

Repeat `--format` to export more than one representation from a single collection.

```bash
ai-bom generate ./model --bundle ./multi.aibom --format cyclonedx-json-1.7 --format spdx-ai
ai-bom inspect ./multi.aibom --mapping --json
```

For `spdx-json-3.0.1`, declare `creator_name`, `creator_type` (`Person` or
`Organization`) and a quoted `created` timestamp under `[spdx]`. See the
[SPDX mapping and limitations](docs/contracts/spdx-ai.md).

For a pipeline that expects individual files, see the
[legacy output options](docs/cli/command-contract.md#single-format-generation)
and the [minimal v1 project](examples/minimal-model-project/aibom.toml).

## Release checks

| Goal | Command |
| --- | --- |
| Check stored files without the model directory | `ai-bom verify release.aibom` |
| Recollect from the original inputs | `ai-bom verify release.aibom --recollect --model-directory model --config model/aibom.toml --json` |
| Trace a model's inputs | `ai-bom lineage release.aibom --subject root --json` |
| Find models affected by a changed node | `ai-bom impact release.aibom --changed NODE_ID` |
| Inspect evidence coverage | `ai-bom coverage release.aibom --by-subject --json` |
| Create a CI report | `ai-bom report release.aibom --format junit --output review.xml` |

Use IDs from `evidence/graph.json` in place of `root` and `NODE_ID`.
Recollection reports identity and semantic agreement separately. A valid bundle
can still contain warnings or a blocked decision. Use `review` to enforce gates.

### Require evidence in CI

For example, save this as `policy.toml` to require license evidence for
datasets directly linked to a model through `trained-on`.

```toml
[[rules]]
subject = "model"
relationship = "trained-on"
require = "dataset.license_declared"
origin = ["declared", "parsed"]
```

```bash
ai-bom review release.aibom --policy policy.toml --fail-on-unknown --json
```

A missing relationship returns `unknown`. Here `--fail-on-unknown` blocks the
release. The rule checks for evidence, leaving interpretation of license terms
to the reviewer. See [multi-hop rules](docs/cli/command-contract.md#policy-v2-and-impact-in-v17)
and [exit codes](docs/cli/output-and-exit-codes.md).

### Bind a statement to a bundle

```bash
ai-bom attest release.aibom --output evidence.statement.json
ai-bom verify release.aibom --statement evidence.statement.json --json
```

The in-toto statement is **unsigned**. Verification checks its binding to
the manifest and evidence ID. Sign it and verify signer identity separately.

## GitHub Action

This workflow assumes a checked-in `model/` directory. Change
`model-directory` to `.` if the repository root contains your project.

```yaml
name: AI-BOM
on: [push]
permissions:
  contents: read

jobs:
  inventory:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7
      - id: bom
        uses: 0disoft/ai-bom-generator@v1.9.0
        with:
          model-directory: model
          report-format: html
      - name: Check generated files
        shell: bash
        env:
          BUNDLE: ${{ steps.bom.outputs.bundle-path }}
          REPORT: ${{ steps.bom.outputs.report-path }}
        run: |
          test -s "$BUNDLE/manifest.json"
          test -s "$REPORT"
```

The Action sets up Python and uv, creates a bundle under `RUNNER_TEMP` by
default and leaves [artifact upload](docs/github-action/artifact-upload.md)
to your workflow. Use `@v1` to follow compatible releases. The example pins
an exact release for reproducibility.

Pass a bundle directory as `baseline` and a local TOML file as `policy` to
add review checks. Explicit legacy output paths select compatibility mode
when `bundle` is `auto`. See [all inputs and outputs](docs/github-action/inputs-and-outputs.md).

## Scope and privacy

AI-BOM Generator reports local evidence. It does not scan for vulnerabilities,
audit datasets, certify compliance or host models. Review paths, source URLs
and model metadata before sharing bundles or reports. Strict redaction is
best effort. Report vulnerabilities privately following [SECURITY.md](SECURITY.md).

## Documentation

- [CLI reference](docs/cli/command-contract.md) · [Shell completion](docs/cli/shell-completion.md) · [Warning codes](docs/contracts/warning-taxonomy-v1.md)
- [Large projects](docs/cli/command-contract.md#large-project-controls) · [Incremental builds](docs/cli/command-contract.md#incremental-builds-in-v12) · [Compose bundles](docs/cli/command-contract.md#composition-plans-in-v16)
- [Changelog](CHANGELOG.md) · [Validation](VALIDATION.md) · [Release operations](docs/ops/release.md)
- [Contributors](CONTRIBUTORS.md) · [Apache-2.0 license](LICENSE)
