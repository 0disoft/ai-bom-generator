# CLI Configuration

Status: Maintained guide
Repository Type: cli-tool

## Purpose

Configuration tells AI-BOM Generator which project metadata and artifacts to
collect. It must make explicit references easy and avoid broad hidden discovery.

## Source of Truth

- Product decision: docs/product/02-spec.md
- Command contract: docs/cli/command-contract.md
- Related ADR: docs/adr/0001-initial-architecture-boundaries.md

## Select a schema

The generator version and TOML schema version are independent. Use a string
for `schema_version`. All three versions support a portable bundle.

| Schema | When to use it | Starter |
| --- | --- | --- |
| `"1"` | One model, including legacy output files | `ai-bom init ./model` |
| `"2"` | Model IDs, ownership, relationships and coverage | `ai-bom init ./model --v2` |
| `"2.1"` | Per-model metadata sources and shard indexes | Extend a v2 starter using the [2.1 contract](../contracts/config-v1.md#per-model-sources-in-config-21) |

For graph configs use `--bundle`. Preview a starter on stdout before saving
it. For an existing v1 project keep the original file for rollback and
create a separate config in the model root.

```bash
ai-bom migrate config ./model/aibom.toml --output ./model/release.toml
ai-bom check ./model --config ./model/release.toml --explain
ai-bom generate ./model --config ./model/release.toml --bundle ./release.aibom
ai-bom verify ./release.aibom --model-directory ./model
```

Review the migration's unassigned references before publishing. Choose
a fresh output directory outside the model tree. For multiple models,
inspect the ownership suggested by `ai-bom init ./model --v2 --multi-model`.

## Configuration responsibilities

- Declare model metadata and a model-card path without copying model-card
  contents into generated output.
- Select model artifact paths or globs.
- Declare dataset references.
- Declare prompt template references.
- Declare eval artifact references.
- Declare training-code references.
- Choose exporter when not supplied by CLI flags; output paths remain CLI-owned.
- Configure warning policy.
- Optionally declare a producer-owned generation marker for cross-file snapshot
  consistency.

## Precedence

Explicit CLI flags override discovered or explicit config values. Explicit
`--config` paths override automatic config discovery. The CLI reads no project settings from environment variables.
Only `<model-directory>/aibom.toml` is discovered automatically.

## Config v1

Without an explicit or discovered config the CLI uses inline defaults
and reports missing optional metadata as warnings.

Config schema v1 covers output format, warning policy, model metadata pointers,
artifact include and exclude patterns, artifact discovery opt-in, dependency
references, dataset references, prompt references, eval references, and training
references. The runtime validates discovered and explicit config files against
the packaged schema before output files are written.

An optional marker uses this shape:

```toml
[generation]
marker = ".aibom-generation.json"
```

The marker file follows `docs/adr/0004-producer-generation-marker.md`. It must
be a complete, target-root-local, non-symlink JSON file no larger than 4 KiB.
The producer enters `writing` before governed file changes and publishes a new
complete generation afterward. Unconfigured projects retain file-by-file
stability checks but do not claim cross-file generation consistency.

`[output].format` may be `cyclonedx-json-1.7` or `spdx-ai`. The SPDX option is a
preview mapping to SPDX 3.0.1 AI Profile terms and marks conformance as
partial. It records unavailable or unsupported SPDX AI fields in the generated
BOM instead of inventing source evidence.

Artifact discovery is disabled by default; `[artifacts].discovery = true` or
`--discover-artifacts` enables it. CLI enable/disable and bounded budget
overrides follow `docs/cli/artifact-overrides.md`. Discovery adds
bounded defaults for common model artifact extensions: `.safetensors`, `.gguf`,
`.bin`, `.pt`, `.pth`, `.ckpt`, and `.onnx`. It excludes hidden, cache,
dependency, virtualenv, build, and Git metadata paths before hashing.

The [default collection ceilings](artifact-overrides.md) are 100,000 visited
entries, 256 candidates per pattern after exclusions, 16 GiB per artifact
and 25 GiB total per run. You can lower the limits. Traversal overflow
discards all matches. A count overflow discards the pattern and a size
overflow skips the affected file.

Dependency parsing supports explicitly selected `uv.lock`, Poetry 2.x
`poetry.lock`, Pipenv `Pipfile.lock` specification 6, requirements files, and
unified conda-lock v1 YAML. It does not auto-discover lockfiles, resolve Poetry
or Pipenv dependency groups, solve Conda environments, or support Conda
explicit/environment lock formats. Poetry 1.x remains unsupported.

## Overrides

See [artifact overrides](artifact-overrides.md) for CLI precedence and bounded config limits.

## Review Blockers

- A command changes without updating help, examples, output, and exit-code expectations.
- JSON output exposes generated or existing file contents.
- Runtime compatibility changes without smoke validation.
