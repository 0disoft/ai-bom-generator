# AI-BOM Generator

[![PyPI](https://img.shields.io/pypi/v/ai-bom-generator.svg)](https://pypi.org/project/ai-bom-generator/)
[![CI](https://github.com/0disoft/ai-bom-generator/actions/workflows/ci.yml/badge.svg)](https://github.com/0disoft/ai-bom-generator/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/0disoft/ai-bom-generator)](https://github.com/0disoft/ai-bom-generator/releases)
[![License](https://img.shields.io/pypi/l/ai-bom-generator.svg)](LICENSE)

AI-BOM Generator is a small Python 3.12-3.14 CLI and GitHub Action for producing an
AI/ML bill of materials from a local model project directory.

It records declared model metadata, in-root `MODEL_CARD.md` paths, model or
checkpoint digests, training-code references, dependency files and parsed
Python packages, dataset references, prompt templates, and eval artifact
references. It produces CycloneDX JSON 1.7 by default. Choose `spdx-json-3.0.1`
for the Core/Software/AI mapping with explicit document metadata or `spdx-ai`
for the partial AI Profile preview.

It is an evidence reporter. It is not a model registry, vulnerability scanner,
legal compliance engine, dataset auditor, or AI governance platform.

## v1.9 quick start

Run these examples with the checked-out source and `uv run --locked`. No
published tag is required. The model directory and output directory must be
disjoint. Use a fresh bundle directory per release.

```bash
uv run --locked ai-bom init ./model --v2 --output ./model/aibom.toml
uv run --locked ai-bom check ./model --json
uv run --locked ai-bom generate ./model --bundle ./release.aibom --format cyclonedx-json-1.7 --format spdx-ai
uv run --locked ai-bom verify ./release.aibom --model-directory ./model
uv run --locked ai-bom migrate inspect ./release.aibom
```

To review a collected release against a previous bundle and local rules,
run one command. Omit either optional input to skip that stage.

```bash
ai-bom review ./release.aibom --baseline ./previous.aibom --policy ./policy.toml --detailed --json
```

Use `--fail-on-change any` to block changes and `--fail-on-unknown` to
block inconclusive rules. The review also honors the recorded generation
decision. [Review options and exit codes](docs/cli/output-and-exit-codes.md#combined-review).

For a new project, choose one of these v2 starter options. Review the
draft on stdout before adding `--output ./model/aibom.toml`.

```bash
ai-bom init ./model --v2 --model-id embedding
ai-bom init ./model --v2 --multi-model
```

Multi-model discovery groups local weights by directory or filename.
Review ownership, especially for shared files and shards. Once the config
is saved, run `ai-bom check ./model --explain` to see per-model sizes,
overlapping include patterns and unlinked references without hashing.
See the [CLI contract](docs/cli/command-contract.md#model-starters-and-preflight-in-v13).

Use [config 2.1](docs/contracts/config-v1.md#per-model-sources-in-config-21)
for separate model cards, local configs and Safetensors shard indexes.
Each path is optional and relative to the project. For example, save this
as `./model/aibom.toml` and adapt the filenames to your checkout.

```toml
schema_version = "2.1"

[coverage]
profile = "release"
fields = ["model_type", "license_declared"]

[[models]]
id = "encoder"
name = "Encoder"

[models.metadata]
config_json = "encoder/config.json"
model_card = "encoder/README.md"
shard_index = "encoder/model.safetensors.index.json"

[[artifacts]]
id = "encoder-weights"
owner = "encoder"
include = ["encoder/*.safetensors"]
```

```bash
ai-bom check ./model --explain
ai-bom generate ./model --bundle ./encoder.aibom --fail-on SHARD_MISSING --fail-on SHARD_UNSELECTED --fail-on SHARD_DUPLICATE --fail-on SHARD_INDEX_INVALID --fail-on MODEL_METADATA_LIMIT_EXCEEDED
ai-bom coverage ./encoder.aibom --by-subject --json
```

Field coverage tracks whether the profile has evidence. Check shard status
separately. A missing index or an invalid source can leave it unassessed.
Index entries never add files to the selection.

For repeated builds, use a private directory to reuse unchanged model
exports. Every generation still reads and hashes the selected files.
Pass `--refresh-cache` to rebuild the exports.

```bash
ai-bom generate ./model --bundle ./build-1.aibom --cache-dir ./.cache/aibom
ai-bom generate ./model --bundle ./build-2.aibom --cache-dir ./.cache/aibom
```

For independently collected models with disjoint IDs and a shared relative
file layout, collect just the changed model and compose it with the retained
bundles. This example assumes subject IDs `base` and `tuned`.

```bash
ai-bom compose ./base.aibom ./tuned.aibom --link tuned:derived-from:base --output ./combined.aibom
ai-bom verify ./combined.aibom --model-directory ./model
ai-bom impact ./combined.aibom --changed base
```

See [incremental builds](docs/cli/command-contract.md#incremental-builds-in-v12)
for cache trust, input compatibility and rollback.

### Compose independent projects

If two projects both use `root`, assign each input a namespace. Artifact
paths must still describe one consistent relative file layout.

```bash
ai-bom compose --source encoder=encoder.aibom --source decoder=decoder.aibom \
  --link decoder.root:derived-from:encoder.root --output combined.aibom --report
ai-bom lineage combined.aibom --subject decoder-root
```

For a repeatable release, save this as `release.toml` beside the two bundles.

```toml
schema_version = "1"

[[sources]]
id = "encoder"
path = "encoder.aibom"

[[sources]]
id = "decoder"
path = "decoder.aibom"

[[links]]
from = "decoder.root"
type = "derived-from"
to = "encoder.root"
```

```bash
ai-bom compose --plan release.toml --dry-run
ai-bom compose --plan release.toml --output release.aibom --report
ai-bom compose --plan release.toml --replace decoder=updated.aibom --dry-run --baseline release.aibom
```

The preview shows source evidence IDs, node mappings, links and the expected
summary. With `--baseline` it also lists detailed changes. To publish an
update, keep the replacement and use `--output` with a fresh directory
instead of the preview flags. See [plan rules](docs/cli/command-contract.md#composition-plans-in-v16)
for pinning, shared components and report integrity.

### Reproduce a release and prepare a statement

```bash
uv run --locked ai-bom verify ./release.aibom --recollect --model-directory ./model --config ./model/aibom.toml --json
uv run --locked ai-bom attest ./release.aibom --output evidence.statement.json
uv run --locked ai-bom verify ./release.aibom --statement evidence.statement.json --json
```

Recollection reports identity and semantic equality separately. Inspect
`changes` on exit 10. The statement binds the exact manifest bytes to the
evidence ID. Sign the statement and check signer identity externally.
`--statement` checks only its contents against the verified bundle.

### Review a release offline

```bash
uv run --locked ai-bom report ./release.aibom --output review.html
uv run --locked ai-bom report ./release.aibom --baseline ./previous.aibom --format markdown --output changes.md
uv run --locked ai-bom inspect ./release.aibom --mapping --json
```

Open the standalone HTML file locally to search evidence by ID or source.
Supply a previous collected bundle for model impact and `--policy rules.toml`
for rule decisions. CI can use `--format junit`. Use a new report path each
time. Mapping compares selected fields against actual exports.

### Trace release changes and explain rules

```bash
ai-bom diff previous.aibom release.aibom --detailed --impact --json
ai-bom policy release.aibom --policy release-policy.toml --baseline previous.aibom --explain
ai-bom review release.aibom --baseline previous.aibom --policy release-policy.toml --detailed --impact --explain --json
```

The impact report lists each affected model once. Paths run from a changed
node to the consuming model. Removed evidence uses the previous graph.

For a model called `tuned`, save the following as `release-policy.toml`.
This rule follows the base model to its training datasets and requires
reported license evidence on every reachable dataset. Missing evidence
blocks the release. This check does not interpret license terms.

```toml
schema_version = "2"

[[rules]]
id = "training-license"
subject = "model"
model_id = "tuned"
path = ["derived-from", "trained-on"]
require = "dataset.license_declared"
quantifier = "all"
on_unknown = "block"
```

See the [policy v2 contract](docs/cli/command-contract.md#policy-v2-and-impact-in-v17)
for baseline comparisons and changed-only rules.

### Direct queries and policy v1

Query the IDs in `evidence/graph.json`. For example, a model called
`tuned` can derive from a model trained on `data`.

```bash
ai-bom lineage ./release.aibom --subject tuned --json
ai-bom impact ./release.aibom --changed data --json
ai-bom diff ./previous.aibom ./release.aibom --detailed --fail-on-change evidence-lost
ai-bom policy ./release.aibom --policy policy.toml --fail-on-unknown
```

Save this example as `policy.toml` to require license evidence for every
dataset directly linked to each model by a training relationship.

```toml
[[rules]]
subject = "model"
relationship = "trained-on"
require = "dataset.license_declared"
origin = ["declared", "parsed"]
```

A model without a matching link returns `unknown`. Use the optional rule
field `id` to scope the rule to one model. See the
[analysis contract](docs/cli/command-contract.md#bundle-analysis-in-v11)
for rule types, baseline checks and uncertainty handling.

For an existing config skip init. Convert it to a new file inside the model
directory and keep the original for rollback.

```bash
ai-bom migrate config ./model/aibom.toml --output ./model/release.toml
ai-bom generate ./model --config ./model/release.toml --bundle ./next.aibom
ai-bom diff ./release.aibom ./next.aibom --fail-on-change artifact --json
```

[Graph declarations](docs/contracts/config-v1.md#graph-configuration-v2)
describe model owners and typed claims. The [portable bundle](docs/contracts/output-manifest-v1.md#portable-bundle-v3)
retains those claims even where a standard export has fewer fields. Treat
the generation result, evidence coverage and warning decision separately.
The GitHub Action in this checkout defaults to bundles and accepts a directory
baseline. Legacy individual output paths continue to select the old contract.

## Install

```powershell
py -3.12 -m pip install ai-bom-generator
ai-bom --version
ai-bom --help
```

With `uv`, you can run the published package without installing it into the
current environment:

```powershell
uv run --python 3.12 --with ai-bom-generator ai-bom --version
uv run --python 3.12 --with ai-bom-generator ai-bom --help
```

## Start a local project

Run these commands from the parent of your model directory. The first command
prints a template for review. Skip the second if you already have a config.

```sh
ai-bom init ./model
ai-bom init ./model --output ./model/aibom.toml
ai-bom check ./model
ai-bom check ./model --json --fail-on MISSING_ARTIFACT --fail-on DEPENDENCY_PARSE_FAILED
ai-bom generate ./model --output bom.json --warning-report warnings.json
```

The template enables bounded artifact discovery and suggests common dependency
files found at the project root. Review those selections before generation.
`init` never overwrites an existing file. `check` inspects configured references
and parses enabled dependency files without hashing model artifacts or writing
output files. Its size estimate can change if files change. Only `generate`
hashes the artifacts and runs exporter validation.

Use `--fail-on` on either command to override the config policy for that run.
Any matching [warning code](docs/contracts/warning-taxonomy-v1.md) triggers
exit 10. All warnings remain visible. Use `--warnings fail` for every warning.

## Quickstart

Clone the repository so the bundled minimal model project is available:

```powershell
git clone https://github.com/0disoft/ai-bom-generator.git
cd ai-bom-generator
uv sync --locked
$out = Join-Path ([System.IO.Path]::GetTempPath()) ("ai-bom-example-" + [System.Guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Path $out | Out-Null
uv run --python 3.12 ai-bom generate examples/minimal-model-project --format cyclonedx-json-1.7 --output (Join-Path $out "bom.cdx.json") --warning-report (Join-Path $out "warnings.json") --summary (Join-Path $out "summary.json")
Get-ChildItem -LiteralPath $out
```

Expected files:

```text
bom.cdx.json
summary.json
summary.json.manifest.json
warnings.json
```

The output directory also retains one dot-prefixed `*.ai-bom.lock`
coordination file per generated destination. These files contain no project
evidence; their stable paths let overlapping writers coordinate across later
invocations.

For the bundled minimal project, `summary.json` reports
`"status": "success"`, `"completeness_status": "complete"`,
`"artifact_count": 1`, and `"warning_count": 0`.

The command writes:

- `bom.cdx.json`: CycloneDX JSON 1.7 BOM.
- `warnings.json`: machine-readable warning report.
- `summary.json`: generation status and output summary.
- `summary.json.manifest.json`: output-set manifest when the default manifest path is used.

Generated output paths must resolve outside the target model project directory.

## Minimal Config

Example `aibom.toml`:

```toml
schema_version = "1"

[output]
format = "cyclonedx-json-1.7"

[model]
name = "minimal-example-model"
version = "0.1.0"
model_card = "MODEL_CARD.md"
license_declared = "NOASSERTION"

[artifacts]
include = ["models/*.safetensors"]

[[dependencies]]
path = "requirements.lock"
type = "pip"

[[datasets]]
name = "minimal-example-dataset"
license_declared = "NOASSERTION"
```

Explicit `uv.lock`, `poetry.lock`, `Pipfile.lock`, requirements-file, and
unified conda-lock v1 YAML references are parsed locally into package components
by default. Use `type = "conda-lock"`, `type = "poetry"`, or `type = "pipenv"`
when a supported lockfile uses a non-standard filename.
Set `parse = false` on a dependency reference to keep file-level evidence only.
Includes, constraints, editable requirement directives, environment solving,
resolution, downloads, and automatic lockfile discovery are not performed.

Parsed package components preserve directly evidenced source locators, indexes,
channels, platforms, revisions, and artifact hashes. Missing provenance stays
absent, and malformed source fields produce warnings instead of invented values.

When `--config` is omitted, the CLI reads `aibom.toml` from the target model
directory if that file exists. It does not search parent directories or alternate
filenames. Artifact discovery defaults are opt-in with
`[artifacts].discovery = true`. The `spdx-ai` export format is available as a
partial SPDX 3.0.1 AI Profile preview; it explicitly marks unavailable SPDX AI
fields instead of inventing missing metadata. The Action is published on
[GitHub Marketplace](https://github.com/marketplace/actions/ai-bom-generator).

## Review a legacy release

```bash
ai-bom generate ./model --format cyclonedx-json-1.7 --format spdx-ai --output-dir ./current
ai-bom verify ./current/manifest.json --model-directory ./model
ai-bom diff ./previous/bom.cdx.json ./current/bom.cdx.json --json \
  --fail-on-change artifact --fail-on-change dependency-removal
```

Verification checks a local output set against its manifest. Supply a
trusted manifest separately if you need assurance about its origin.
Comparison accepts two generated BOMs of the same format. Exit 10 indicates
a policy match, and exit 20 indicates invalid input or verification failure.

To compare in a workflow, pass a local baseline
to the composite Action. It writes change counts to the Step Summary.

```yaml
- uses: ./
  with:
    model-directory: ./model
    baseline: ./previous/bom.cdx.json
    fail-on-change: artifact,dependency-removal
```

See [review policies and matching rules](docs/cli/command-contract.md#release-review).

## Inspect local model metadata

Add the switches you want to `aibom.toml`. Each defaults to false.

```toml
[metadata]
artifact_headers = true
config_json = true
model_card = true
```

Run `ai-bom check ./model --json --fail-on MODEL_METADATA_CONFLICT` before
generation. For example, if `[model].model_type` is `llama` and the root
`config.json` reports `mistral`, the BOM retains both claims and their paths.
Check reports a warning without copying the values into the report.

Header inspection applies to selected SafeTensors and little-endian GGUF
v2/v3 files. Model card inspection reads only leading YAML front matter in
the configured card or `MODEL_CARD.md`. No model code runs. Inspect the
[allowlist and limits](docs/contracts/config-v1.md#local-model-evidence)
before sharing a BOM, since repository names and local paths may be private.

## Large projects

When your storage supports concurrent reads, try two or four workers for
sharded models. One worker is the default. Each file is hashed from scratch.

```bash
ai-bom generate ./model --hash-workers 4 --fail-on DEPENDENCY_RUN_LIMIT_EXCEEDED \
  --output bom.json --warning-report warnings.json
```

Across dependency files, each run accepts up to 16 MiB of input, 10,000
package records and 50,000 artifact hashes. If a file would exceed a limit,
that file and later files retain only their references. Put important files
first or set `parse = false` for reference-only inputs. Use `ai-bom check
./model --json` to inspect warnings before hashing.

## Generate multiple formats

Set document metadata for the compatible SPDX format in `model/aibom.toml`.
Replace the example name and timestamp with those of the BOM author and document.

```toml
[spdx]
creator_name = "Example Organization"
creator_type = "Organization"
created = "2026-01-01T00:00:00Z"
```

```sh
ai-bom generate ./model --format cyclonedx-json-1.7 --format spdx-json-3.0.1 --output-dir ./reports
```

This hashes selected artifacts once and writes `bom.cdx.json`, `bom.spdx.json`,
`warnings.json`, `summary.json` and `manifest.json`. Add `--format spdx-ai` for
the partial preview in `bom.spdx-ai.json`. Directory runs use summary and
manifest v2. Use the [manifest contract](docs/contracts/output-manifest-v1.md)
to identify files in the current run. Explicit legacy Action paths select one format.

## CLI

For the opt-in `spdx-json-3.0.1` compatibility format, declare `[spdx]`
`creator_name`, `creator_type` (Person/Organization) and quoted `created`
timestamp in `aibom.toml`. `--document-created` overrides the timestamp.
Missing values are errors; neither current time nor user identity is inferred.
See [mapping scope and migration](docs/contracts/spdx-ai.md).
The existing `spdx-ai` partial preview is unchanged.

```text
ai-bom --version
ai-bom generate <model-directory> [--config <path>] [--format <cyclonedx-json-1.7|spdx-ai|spdx-json-3.0.1>] --output <bom.json> --warning-report <warnings.json> --summary <summary.json> [--manifest <manifest.json>] [--error-report <error.json>]
```

Missing optional metadata is reported as warnings without pretending the BOM is
complete. Unreadable required files, invalid config, unsupported exporters,
unsafe paths, and invalid generated BOM output fail with non-zero exit codes.
Add `--error-report <path>` when CI needs a strict-redacted, versioned JSON
failure envelope instead of parsing terminal output. Successful runs remove a
stale report at that requested path.

## GitHub Action

```yaml
- uses: actions/checkout@v7

- id: ai-bom
  uses: 0disoft/ai-bom-generator@v1.9.0
  with:
    model-directory: .
    warnings: allow

- name: Verify AI-BOM outputs
  shell: bash
  run: |
    set -euo pipefail
    test -s "${{ steps.ai-bom.outputs.bom-path }}"
    test -s "${{ steps.ai-bom.outputs.warning-report-path }}"
    test -s "${{ steps.ai-bom.outputs.summary-path }}"
    test "${{ steps.ai-bom.outputs.status }}" = "success"
```

The action prepares Python 3.12 and the uv version declared in `action.yml`, disables the setup-uv
GitHub cache, and invokes the packaged CLI with `uv run --project --locked`.
Its virtual environment and uv download cache stay under `RUNNER_TEMP`; the
caller repository is not used for action runtime state.
When `format` or `warnings` inputs are omitted, the action lets the CLI use the
discovered or explicit config values and CLI defaults. Generated files are
written to explicit paths when provided, or to a run-unique directory under
`RUNNER_TEMP`.
Explicit relative output paths resolve from `GITHUB_WORKSPACE`. `redaction: off`
is an intentional local-debugging escape hatch that can place secret-shaped
values in generated artifacts; strict redaction is still best effort, so do not
put credentials in declared evidence or lockfile locators.

Summary-derived action outputs are published only when the generation manifest
matches the BOM, warning report, and summary files from the current run.

Use `@v1` for compatible 1.x updates, or pin the exact `@v1.9.0` tag when a
workflow needs release reproducibility. GitHub-enforced immutable releases
apply to versions published after `v0.2.0`.

## Validation

Local validation source of truth is [VALIDATION.md](VALIDATION.md).

```powershell
uv sync --locked
uv run --python 3.12 python -m compileall -q src tests scripts
uv run --python 3.12 ruff check src tests scripts
uv run --python 3.12 python -m unittest discover -s tests -v
uv build
uv run --python 3.12 python scripts/verify_wheel.py dist
uv run --python 3.12 python scripts/verify_github_action.py
```

Post-release verification:

```powershell
$env:RELEASE_VERSION = "1.9.0"
$env:PUBLISH_RUN_ID = "<successful-publish-run-id>"
$env:SMOKE_RUN_ID = "<successful-exact-version-action-smoke-run-id>"
uv run --python 3.12 python scripts/verify_release.py --version $env:RELEASE_VERSION --publish-run-id $env:PUBLISH_RUN_ID --smoke-run-id $env:SMOKE_RUN_ID
```

## Project Docs

- [Product spec](docs/product/02-spec.md)
- [CLI contract](docs/cli/command-contract.md)
- [GitHub Action contract](docs/github-action/action-contract.md)
- [Release operations](docs/ops/release.md)
- [Changelog](CHANGELOG.md)

## Security

Report suspected vulnerabilities privately through the repository Security tab.
Do not include real credentials, model weights, prompts, or private datasets.
See [SECURITY.md](SECURITY.md) for supported versions and reporting guidance.

## License

Apache-2.0.
