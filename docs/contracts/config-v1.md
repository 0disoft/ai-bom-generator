# Configuration schemas

Status: Accepted contract

## Purpose

Choose the schema that matches `schema_version` in the selected TOML file.
The runtime uses copies under `src/ai_bom_generator/config/schema/` that
must match these public schemas.

- [v1](../../schemas/aibom-config-v1.schema.json) covers the single-model
  sections below and supports all three generation modes.
- [v2](../../schemas/aibom-config-v2.schema.json) requires `models` and
  supports [graph declarations](#graph-configuration-v2) and field coverage.
- [v2.1](../../schemas/aibom-config-v2.1.schema.json) adds
  [per-model sources and shard indexes](#per-model-sources-in-config-21).

See [configuration and migration](../cli/configuration.md) for examples.

## Filename

`aibom.toml` is the default config filename. When `--config` is omitted, the CLI discovers only
`<model-directory>/aibom.toml`. It does not search parent directories, alternate
filenames, or environment variables. If the target-root `aibom.toml` is absent,
the CLI uses inline defaults and reports missing optional metadata as warnings.

## Required Properties

- `schema_version`: config schema version.

`output.format` is optional; omission uses the CLI default unless overridden.

## Sections

- `warning_policy.missing_metadata`: `warn` or `fail`; unsupported-field
  warnings are not separately configurable in TOML. The CLI can select
  individual warning codes for a run with repeatable `--fail-on CODE`.
- `generation.marker`: optional target-root-relative producer generation marker
  path governed by ADR 0004.
- `output.format`: `cyclonedx-json-1.7`, `spdx-ai` or `spdx-json-3.0.1`.
- `spdx`: optional document metadata table with `creator_name`, `creator_type`
  (Person or Organization), and `created` (quoted timestamp with timezone).
  These are required only for the compatibility format; CLI
  `--document-created` can supply or override `created`.
- `model`: declared model metadata and model-card path.
- `metadata`: optional local evidence switches, each boolean and off by default.
- `artifacts`: include and exclude patterns for model artifacts and checkpoints,
  plus explicit opt-in artifact discovery.
- `dependencies`: explicit dependency-file references, scalar metadata, and an
  optional `parse` boolean.
- `datasets`: declared dataset references.
- `prompts`: declared prompt references; prompt contents are never included.
- `evals`: declared eval artifact references.
- `training`: declared training-code or pipeline references.

The config file is limited to 1 MiB. `artifacts.include` and
`artifacts.exclude` accept at most 256 patterns each. The five reference
sections (`dependencies`, `datasets`, `prompts`, `evals`, and `training`) accept
at most 1,000 entries in total; each individual section is also schema-bounded
to 1,000 entries. Inputs over these budgets fail before collection or output
writes.

## Supported Field Values

The executable implementation collects scalar string, number, and boolean values
from metadata and reference sections. Structured values such as arrays or nested
tables are ignored with an `UNSUPPORTED_CONFIG_FIELD` warning until the field is
explicitly modeled.

The runtime schema validates section shape, config version, artifact pattern
types, artifact discovery opt-in type, warning-policy field names and values,
known top-level sections, and known path fields before output files are written.
It intentionally allows
unknown nested values in metadata/reference
objects so the collector can emit `UNSUPPORTED_CONFIG_FIELD` warnings instead of
silently dropping user intent.

## Local model evidence

The three independent `[metadata]` settings apply to check and generate.
No fallback to parent directories, alternate filenames or network lookup
is permitted. Unknown switches or non-booleans fail config validation.

| Switch | Source | Limit |
| --- | --- | --- |
| `config_json` | Root `config.json`, UTF-8 object | 1 MiB |
| `model_card` | Configured card or root `MODEL_CARD.md`, UTF-8 YAML between initial standalone `---` lines | 64 KiB including delimiters, depth 16 |
| `artifact_headers` | Selected .safetensors or .gguf files in sorted relative path order | 4 MiB each, 32 MiB in total, 64 files |

Config and card fields are limited to model_type, architectures, library_name,
pipeline_tag, license, license_declared and base_model. Values are printable
strings of up to 512 UTF-8 bytes after normalization. Architectures and base
models also accept lists of up to 16 identifiers normalized to sorted distinct
comma-separated values. YAML scalars are text. Tags, anchors, aliases and
duplicate keys are rejected. Card prose, unlisted fields, tensor names and
tokenizer entries are omitted.

Both binary readers report format and tensor count (at most 50,000).
SafeTensors reports dtype labels and explicit __metadata__ model_type,
architecture, quantization and quantization_method values. GGUF v2/v3
little-endian reports the version, numeric GGML type IDs, general.architecture,
general.license, general.file_type and general.quantization_version when
present. Limit GGUF to 4,096 metadata pairs and 262,144 elements per flat
array. Nested arrays and unrecognized structural encodings are unsupported.
Headers allow at most 32 distinct tensor types. Inspection checks structure
and bounds. It cannot certify tensor payload integrity or model correctness.

When enabled, claims include corresponding scalar declarations from `[model]`
with their configuration locations. Each has a field, string value, origin
(declared, parsed or observed), source (relative path, field and collector)
and status (reported or conflict). Normalize architecture to model_type and
license to license_declared. Compare non-masked model-level values after
trimming. Ignore empty values and NOASSERTION. Compare architectures and
base_model as sets of trimmed identifiers, accepting comma-separated
scalar representations. Preserve original list order in typed claims.
Warn once per differing field per model. In graph configurations, declared
aliases also participate when optional metadata reads are disabled.
Shard-specific type, quantization and count claims remain independent.
No observation replaces the model's declared identity or license.

CycloneDX stores the JSON array in the metadata component property
`ai-bom:model-evidence`. SPDX preview stores `aiBom:modelEvidence` directly
on the AI package and compatible SPDX stores it in the package's JSON comment.
Absent claims add no property. A missing, unsupported, malformed or changed
source produces `MODEL_METADATA_INVALID`. Oversized sources or exhausted
budgets produce `MODEL_METADATA_LIMIT_EXCEEDED`. Omit the affected claims,
preserve selected hashes and use `--fail-on MODEL_METADATA_CONFLICT` to
gate disagreements. Existing required-path and symlink rules still apply.

## Artifact Discovery

Artifact discovery is disabled by default. `[artifacts].discovery = true` is the
config opt-in control. CLI enable/disable and bounded limits follow `docs/cli/artifact-overrides.md`. When enabled, the collector adds
bounded default model artifact patterns for `.safetensors`, `.gguf`, `.bin`,
`.pt`, `.pth`, `.ckpt`, and `.onnx` files. Explicit `[artifacts].include`
patterns may still be used with discovery.

Discovery applies built-in excludes for hidden, cache, dependency, virtualenv,
build, and Git metadata paths before hashing. Discovery still uses the artifact
match-count, single-file byte, total-byte, target-root, symlink, and
no-fabrication warning policies.

## Producer Generation Marker

`[generation].marker` optionally points to a caller-owned JSON file inside the
target root. The file is limited to 4 KiB, may not be a symlink, and must contain
only `schema_version`, `generation`, and `state`. Collection starts only from a
`complete` marker and succeeds only when the same complete marker bytes remain
after all governed reads.

The producer must atomically publish `state = "writing"` before changing any
governed input, then atomically publish a new generation with
`state = "complete"` after finalizing every input. The CLI never creates or
repairs the marker and never copies the raw generation value into output.

## Precedence

Explicit CLI flags override config values. Explicit `--config` paths override
automatic discovery. When `--format` is omitted, the executable implementation
uses `[output].format` from the discovered or explicit config file and falls
back to `cyclonedx-json-1.7` when the config does not declare an output format.
When `--warnings` is omitted, `[warning_policy].missing_metadata = "warn"` maps
to the executable `allow` behavior and `"fail"` maps to the executable `fail`
behavior. The CLI `--warnings` flag overrides this config value.
The CLI does not read project settings from environment variables.

## Dependency Lockfiles

Dependency-file intake is config-driven. Every `[[dependencies]]` entry keeps
its declared file path and scalar metadata as evidence. Supported Python files
are also parsed unless `parse = false`:

- `type = "uv"` or an undeclared type with path `uv.lock` parses the TOML
  `package` array.
- `type = "pip"` or `type = "requirements"` parses PEP 508 requirement lines,
  including exact pins, ranges, markers, extras, direct URLs, continuations,
  and hash options.
- `type = "conda-lock"` parses the unified conda-lock v1 YAML package array,
  including Conda and pip managers, declared platforms, remote package URLs,
  matched metadata channels, and MD5 or SHA-256 artifact hashes.
- `type = "poetry"` parses Poetry 2.x TOML package arrays, including exact
  versions, package markers, per-file artifact hashes, package source locators
  or indexes, and resolved Git revisions.
- `type = "pipenv"` parses Pipenv `Pipfile.lock` specification 6 JSON, including
  exact versions, artifact hashes, extras, PEP 508 markers, declared package
  indexes, Git references, remote files, and local paths.
- When `type` is absent, `requirements*.txt` and `requirements.lock` paths use
  the requirements parser. Exact filenames `poetry.lock` and `Pipfile.lock` use
  the Poetry and Pipenv parsers. `conda-lock.yml`, `conda-lock.yaml`, and
  `*.conda-lock.yml|yaml` paths use the conda-lock parser.

Requirements-file includes, constraints, editable installs, local paths,
dependency or Conda environment solving, package downloads, and automatic
discovery are not followed. Conda explicit and environment lock formats are not
treated as unified conda-lock YAML. Poetry 1.x metadata hash layouts, project
dependency resolution, selected dependency-group inference, and local source
reads are not performed. Pipenv dependency-group selection, dependency
resolution, and local source reads are not performed. Unsupported or malformed
entries produce warnings and no fabricated package components. Package-lock
and other formats remain unsupported.

Parsed package evidence uses one normalized source contract. It preserves the
source kind plus strict-redacted locator, channel, index, platform, revision,
and artifact hashes when the selected parser has direct evidence for those
fields. uv registry sources populate the source index, uv Git sources preserve
their resolved fragment or declared revision, uv sdist and wheel entries retain
their hashes and locators, and requirements retain `--hash` plus recognized
direct-URL fragment hashes. Platform markers remain marker expressions; they
are not flattened into an invented platform value. Conda-lock package platforms
must appear in `metadata.platforms`; package URLs are preserved as locators, and
channels are emitted only when a declared metadata channel matches that URL.
Poetry registry packages remain source type `registry`; legacy source URLs map
to source indexes, Git sources preserve their resolved reference when present,
and file hashes retain their declared artifact filename as locator evidence.
Poetry package groups and package extras are not converted into selected extras
because the lockfile does not prove which installation selection the caller used.
One marker shared by every group is preserved. Differing group-specific markers
produce a partial warning and remain absent because one flat marker would
misrepresent the unresolved group selection.
Pipenv `default` and `develop` entries are collected without claiming either
group was selected. An explicit entry index resolves through `_meta.sources`;
unknown source names remain raw index evidence with a partial warning. Git
references and package hashes are preserved directly, while remote files and
local paths are never opened.

All normalized source fields and artifact hashes participate in package
identity, so equal names and versions backed by different sources or artifacts
remain distinct BOM components. Each package is limited to 256 distinct
artifact hash records, where equal digests from different artifact locators
remain separate evidence. Unsupported or malformed source evidence warns and remains
absent rather than being fabricated.

Across all dependency declarations, check and generate reserve at most
16 MiB of input and accept up to 10,000 package records and 50,000 artifact
hash records. Counts apply after file-level normalization and before merging
files. The first run overflow emits `DEPENDENCY_RUN_LIMIT_EXCEEDED` and
leaves that file and later files as references only. Declaration order
determines which files have priority. These limits are fixed.

## Review Blockers

- Config accepts implicit secrets or network credentials without a redaction policy.
- Config requires prompt, dataset, eval, or model-card contents to be copied into output.
- Config permits target-root escape or symlink escape by default.

## Graph configuration v2

The standalone schema is `schemas/aibom-config-v2.schema.json`. Use
`schema_version = "2"` and at least one entry in `models`. All IDs are
globally unique and match `^[a-z][a-z0-9_-]{0,63}$`. Up to 32 models share
one collection and up to 256 include patterns. The following example declares
two models with separate artifacts and one explicit derivation.

```toml
schema_version = "2"

[coverage]
profile = "release_v1"
fields = ["license_declared", "model_type"]

[[models]]
id = "base"
name = "Base"
model_type = "example"
parameters = 7000000000
architectures = ["ExampleModel"]

[[models]]
id = "tuned"
name = "Adapter"

[[artifacts]]
id = "weights"
owner = "base"
include = ["base/*.safetensors"]

[[artifacts]]
id = "adapter"
owner = "tuned"
include = ["adapter/*.safetensors"]

[[datasets]]
id = "training_set"
name = "Training subset"

[[relationships]]
from = "tuned"
type = "derived-from"
to = "base"

[[relationships]]
from = "tuned"
type = "trained-on"
to = "training_set"
```

With one selected file per group, generating both `cyclonedx-json-1.7`
and `spdx-ai` produces four exports. The example deliberately leaves the
dataset license unspecified. Expect `MISSING_DATASET_LICENSE` until you
supply a supported declaration backed by the source.

Each reference in dependencies, datasets, prompts, evals and training has
an ID and optional model owner. An owner implies a contains edge. Explicit
edges support derived-from, contains, trained-on, evaluated-with, depends-on
and generated-by. Derivation is acyclic between models. Endpoints must exist.
Unassigned references stay in the graph. A single model projects all references
for compatibility. A multi-model export selects explicitly linked references.

Move artifact exclude, discovery and limits into `[selection]`. Multiple
subjects require explicit includes. Root config.json and card parsing are
limited to one subject. Header observation supports multiple subjects.
Use finite JSON-compatible metadata. Arrays and objects are preserved as
typed claims. No types or links are inferred when importing old BOMs.

## Per-model sources in config 2.1

Set `schema_version = "2.1"` and use the optional `[models.metadata]`
table immediately after each corresponding `[[models]]`. Its only keys
are `config_json`, `model_card` and `shard_index`. Each value is a
normalized project-relative path with forward slashes. Use a single
format for each path. Avoid combining a root switch with a per-model
source of the same kind. The root model-card and config switches still
require a single model. A plain `models.model_card` remains a reference.
See `schemas/aibom-config-v2.1.schema.json`.

Config and card reads retain the field allowlist and strict masking. Shared
sources are read once and compared with each model independently. Config
2.1 identifies conflict warnings by model and field. Unique scoped reads
share a 32 MiB budget. The individual limits are 1 MiB for JSON config,
64 KiB for initial YAML front matter and 4 MiB per shard index. Invalid
sources are omitted with warnings. Unsafe configuration paths fail early.

A `.safetensors.index.json` file must have a nonempty `weight_map`
with unique tensor keys. Values are normalized relative paths ending in
`.safetensors`, resolved under the index directory. Multiple tensors may
reference one shard. Up to 4,096 distinct paths are allowed. Presence
checks never open weights or extend artifact selection. A duplicate means
several groups of one owner select the same shard. Sharing a shard across
owners is allowed. Source paths, SHA-256, shard status and counts are
recorded. Warnings include a count and the first affected path. Tensor keys
and original mappings are discarded. Completeness covers the indexed
filenames only. It does not validate tensor structure or payloads.

For rollback, keep the original v2 config. Remove the nested source tables
before reverting to version 2. Regenerate to replace the evidence. Existing
v2 arbitrary metadata cannot opt into the new reads.
