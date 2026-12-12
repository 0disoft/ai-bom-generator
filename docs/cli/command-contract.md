# Command Contract

Status: Accepted contract
Repository Type: cli-tool

## Repository Type Contract

This repository type owns command behavior, arguments, flags, config loading, exit codes, terminal output, JSON output, runtime compatibility, and shell integration contracts.

## Source of Truth

- Product decision: AI-BOM Generator is a local evidence collector and BOM exporter.
- Technical owner: [maintainer policy](../ops/maintainer-policy.md).
- Related ADR: docs/adr/0001-initial-architecture-boundaries.md

## Reproducibility and detached statements in v1.9

`verify BUNDLE --recollect --model-directory DIR --config FILE [--json]`
requires a collected bundle directory disjoint from the model and an explicit
trusted config inside the model directory. Repeat generation overrides for
`--discover-artifacts` or `--no-discover-artifacts`, `--max-artifact-matches`,
`--max-artifact-bytes`, `--max-total-artifact-bytes` and `--max-scan-entries`.
Only strict redaction is used. Recollect each source of a composition separately.
Imported legacy evidence cannot be recollected directly.

`attest BUNDLE --output FILE` publishes a deterministic unsigned statement to
a fresh path outside the bundle on a filesystem supporting hard links.
`verify BUNDLE --statement FILE [--model-directory DIR] [--json]` compares
the entire parsed statement after bundle verification and optional rehashing.
Verify the external signature and signer first, then supply the authenticated
JSON payload. Neither mode accepts `--output-root`. Run them separately.

## Supported contracts

| Surface | Versions supported in 1.9 | Upgrade path |
| --- | --- | --- |
| Config | 1, 2, 2.1 | `migrate config OLD --output NEW` for v2, opt into 2.1 metadata explicitly |
| Manifest / summary | 1 single, 2 multi-file, 3 bundle | `migrate bundle MANIFEST --output NEW_DIR` for inspection or regenerate from source |
| Warning / error | warnings 1 legacy, 2 bundle, errors 1 | Keep the warning report paired with its manifest |
| Checks / policies | checks 1–3, policy and policy reports 1–2 | Select the matching config and rule schema |
| Analysis | review and detailed diff 1–2, bundle diff 2, lineage, impact, coverage and mapping 1 | Opt into impact and explanation explicitly |
| Release evidence | recollect, statement and statement-check 1 | Retain the original manifest alongside its detached statement |

No removals are scheduled in 1.x. Single and multi-file modes remain
compatibility interfaces. Before retiring them in a future major, generate
a fresh collected bundle and compare it with the original project. Keep
the original config and files for rollback. Migration cannot recover
original evidence from an export.

## Release reports and mapping in v1.8

`ai-bom report BUNDLE --output FILE [--format html|markdown|junit]`
reads a verified collected bundle. HTML is the default. `--baseline DIR`
enables detailed changes and model impact. `--policy FILE` enables explanations.
The review options `--model-directory`, `--fail-on-unknown` and repeatable
`--fail-on-change` apply with the same input requirements.

To retain review JSON, use `review --report-format FORMAT --report-output FILE`.
The two flags go together. `--step-summary-output FILE` independently writes
short Markdown with up to 50 rows per table and 120 characters per cell.
Use fresh paths outside both bundles and the supplied model directory.
Publication requires hard links in the destination directory. Each report
is limited to 64 MiB.

`ai-bom inspect BUNDLE --mapping [--json]` compares selected model metadata,
artifact digests, dependency identities and provenance with verified exports
per subject and format. Ambiguous legacy references and unsupported graph
relationships cannot establish preservation. This check covers selected
fields only and does not certify standards conformance or a full round trip.

## Integrated review in v1.5

`ai-bom review BUNDLE [--baseline DIR] [--policy FILE] [--model-directory DIR]
[--detailed] [--fail-on-change POLICY] [--fail-on-unknown] [--json]` reads
collected bundles only. Supply a baseline to compare and provide prior
evidence to rules. Detailed mode and repeatable change gates require a
baseline. Detailed-only gates require explicit detailed mode. Strict unknown
handling requires a policy. Model-directory rehashing applies to the current
bundle only. By default the command writes no files. Use the individual verify, policy
and diff commands to perform independent checks.

## Coverage in v1.4

`coverage DIR [--by-subject] [--json]` verifies a collected bundle and
reports field counts for its coverage profile. Use `--by-subject` to see
the contributing evidence IDs, origins, source locations and guidance for
each model. Shard status is a separate observation. No project files are
opened. Imported legacy projections require recollection. Use
[config 2.1](../contracts/config-v1.md#per-model-sources-in-config-21)
for model-specific source paths. Generate with `--bundle`.
`init --v2` continues to produce config 2 without extra read permissions.

## Model starters and preflight in v1.3

`init PROJECT --v2` builds a graph starter directly. Choose at most one
of the following options. Review the result before saving it, or use
`--output PROJECT/aibom.toml` to create a new file. Existing files are
never overwritten.

- `--model-id embedding` sets a single model ID and prefixes suggested
  dependency IDs. IDs start with a lowercase ASCII letter and contain
  up to 64 lowercase letters, digits, underscores or hyphens.
- `--multi-model` inspects local artifact names and sizes with the discovery
  exclusions and limits. Each top-level directory (or subdirectory of
  `models/`) forms one proposed model. Files directly in the project or
  `models/` use the filename stem, grouping numbered `-NNNNN-of-NNNNN`
  shards. Generated IDs are unique within this draft. Explicit includes
  preserve relative filenames. Review the inferred groups. Relationships
  and dependency ownership are left to the user.
- A project without matches gets two editable placeholders. A single
  detected group, more than 32 groups, more than 256 selected files,
  over-budget scans or unsafe literal paths require manual selection or
  a narrower root. No model contents are read during initialization.

`check PROJECT --explain [--json]` uses the selected files after limits.
Each owner counts a file once even when several of its patterns match.
The global size counts shared files once. Unlinked references have neither
a declared owner nor any relationship. Explicit overlapping includes
are informational. Disable `--explain` to use the previous check contract.

## Incremental builds in v1.2

`generate PROJECT --bundle DIR --cache-dir CACHE [--refresh-cache]`
uses a trusted private local directory outside the project and bundle.
Use strict redaction and keep error reports outside the cache. The cache
contains BOM data. Protect it as you would the exports. Never restore
it from untrusted contributors. Checksums detect accidental corruption
and cannot authenticate the writer.

Every invocation selects and hashes all current artifacts and evaluates
the warning policy. The cache keeps one entry per resolved project,
subject and format. Tool version, the normalized subject view and
applicable SPDX creation metadata determine reuse. Changed inputs, an
unreadable entry or `--refresh-cache` trigger regeneration. Remove the
directory to purge old slots, including deleted subjects. Omit the flag
to run an uncached build. Cache write failures are reported on stderr.

`compose A B [MORE ...] --output NEW [--link FROM:TYPE:TO ...]` accepts
2–32 verified collected directories and up to 32 subjects in total.
`--bundle` aliases `--output`. Use a fresh destination outside every
input. Config v2 lets each input declare distinct IDs. All node IDs must
be disjoint, including component IDs. Coverage profiles, generation
markers and Git observations must agree. Identical relative artifact
paths must have identical sizes and digests. Imported legacy sets require
recollection. Cross-input links follow config v2 relationship rules.
The graph records the new links. Existing projections retain their own
content and receive new identifiers scoped to the combined evidence.

Retain the source bundles. To replace one model, recollect its source
bundle and repeat composition with the remaining sources and links.
Use `verify NEW --model-directory PROJECT` to check the original bytes,
then rerun `policy` on the resulting graph. To roll back, select the
previous bundle. Version 1.1 can verify and analyze the combined output.

## Composition plans in v1.6

Choose one input mode. Positional paths keep the original disjoint-ID
contract. Repeated `--source ID=DIR` options namespace each bundle. A
`--plan FILE` owns both sources and links. Use `--link A.ID:TYPE:B.ID`
with named inputs. Plan links use the same qualified endpoints in separate
`from`, `type` and `to` fields. Endpoints must exist in different inputs.
All modes retain the 2–32 input and 32 total model limits.

The plan is a local regular UTF-8 TOML file up to 1 MiB matching
`schemas/aibom-compose-plan-v1.schema.json`. Each source has a unique
`id`, a normalized relative `path` below the plan directory without
symlinks, and an optional `evidence_id` copied from the verified summary.
This pin covers canonical evidence only. Changes to exports or warning
policy alone need not change it. Repeat `--replace ID=DIR` to select new
paths for existing sources. CLI paths resolve from the working directory.
Pinned sources still require the expected ID. Review and edit the plan
when updating a pin. Every selected bundle is verified on every run.

Names use the graph ID grammar. The normal output ID is `namespace-id`.
Over 64 characters, use the first 39 characters, a hyphen and 24 hex
characters of the SHA-256 of the canonical namespace and ID pair.
Collisions are rejected. The mapping in the preview gives the final IDs.
Original evidence source locations, user values and artifact paths stay
in input coordinates. The same artifact path with different bytes blocks
composition even across namespaces.

Explicitly share a component by appending a table like this to the plan
when both source graphs contain the respective declarations.

```toml
[[shared]]
id = "common-data"
members = ["encoder.datasets-0", "decoder.datasets-0"]
```

Use a unique output ID and one component per participating source. Model
subjects cannot be shared. Kinds, revisions, claim contents and associated
package occurrences or artifact identities must agree. Identical shared
claims collapse while distinct source locations survive. Each participating
source retains a mapping to the shared ID. Independent graph declarations
remain distinct by default. A physical package occurrence can still have
multiple declaration references.

`--dry-run` validates the proposed collection, bindings and report sizes
without writing files. Optional `--baseline DIR` requests a detailed
comparison against a verified collected release during preview only.
`--report` stages `reports/composition.json` with the new bundle. Keep this
file with the original inputs for traceability. It is outside the v3
manifest and is **not authenticated by verify**. Recreate the preview
from trusted original inputs to cross-check it. Discard a failed output
directory and publish to a fresh path. Retain the previous release for rollback.

## Policy v2 and impact in v1.7

`diff OLD NEW --detailed --impact` traces change indexes to models.
`review NEW --baseline OLD --detailed --impact` uses the same verified
snapshots. Impact requires detailed comparison and never changes the gate.
Changes, additions and moves use the current graph. Removals and evidence
loss use the previous graph. Relationship changes affect the source and
its consumers. Package changes use the references of the exact unmatched
record. Artifact paths follow their recorded owner. No ownership is inferred
for global observations or unlinked declarations.

Use `policy DIR --policy FILE --explain` or add `--explain` to a review
with a policy. Explanations include rule and model IDs, target judgments,
relationship paths, available source locations and guidance. They omit
claim values. The original direct policy is still selected when the file
omits its version or specifies version 1.

A [v2 policy](../../schemas/aibom-policy-v2.schema.json) starts with
`schema_version = "2"`. Keep the file within 1 MiB and 1–100 rules.
Each rule uses a unique `id`, `subject = "model"`, an optional exact
`model_id` and a `require` predicate. In v1, `id` selects a model.
Rename that selector to `model_id` when migrating and give the rule its
own ID. Replace a single `relationship` with a one-element `path`.
Retain v1 for its direct base ID set comparison (`model.unchanged`).

- `path` follows zero to four exact forward relationship types. An empty
  path tests the subject itself. Dataset and artifact rules require a path.
  Artifact paths end with `contains` and evaluate explicit owner/group pairs.
  Each step keeps a deterministic witness per node. Evaluation stops with
  exit 20 above 10,000 evaluated targets across the policy.
- Model and dataset claim predicates support the fields and origin filters
  listed under v1 below. `artifact.sha256` checks recorded observations.
  Conflicts and rejected origins are negative matches. Missing usable
  evidence or a missing target yields unknown.
- `quantifier` defaults to `all`. One negative defeats all. One positive
  satisfies `any` and defeats `none`. Otherwise an unresolved target yields
  unknown. An empty target set also yields unknown. `on_unknown` defaults
  to `report`. Set it to `block` to block an unresolved rule for a model.
  `--fail-on-unknown` applies this to every rule.
- `model.revision_unchanged`, `dataset.revision_unchanged` and
  `artifact.revision_unchanged` compare declaration revisions.
  `artifact.content_unchanged` compares SHA-256 multisets, so renames alone
  pass. `model.evidence_preserved` checks that reported evidence counts
  for each field and origin have not decreased. Comparison predicates
  require baseline evidence for a conclusive decision. Omit `origin`.
- `changed_only = true` selects current targets with a new or changed
  witness, declaration, claim, outgoing link or scoped artifact observation.
  Unchanged targets alone give `skipped`. Removed targets yield unknown
  for changed-only and comparison rules. Omitting the baseline for a
  changed-only rule also yields unknown. To reject removals explicitly,
  combine the policy with change gates in `review`.

To roll back, retain the v1 policy and omit the new flags. Bundle contents
and the portable manifest format do not change.

## Bundle analysis in v1.1

These commands verify local collected bundles before analysis. Imported
legacy exports require recollection. All commands accept `--json`.

- `lineage DIR --subject ID` follows outgoing edges. `impact DIR --changed ID`
  follows incoming edges. Use a model or component ID from the graph.
  Distance one is direct. Each reachable node has one shortest ID path
  in traversal order. Results include all traversed edges in recorded
  orientation, even across cycles. Edge evidence IDs hash the canonical
  edge object. Unlinked components are listed separately. No link is
  inferred from a matching name or file path.
- `diff OLD NEW --detailed` accepts different export formats. Use repeatable
  `--fail-on-change` with existing categories or `moved`, `content-changed`,
  `updated`, `origin-changed`, `relationship-changed`, `evidence-lost` and
  `conflict-introduced`. A move pairs exactly one removed and one added
  path with identical content in the same owner and group. Ambiguous copies
  remain additions and removals. A package update compares versions, ignoring
  line movement. Origin includes source location. A field can have multiple
  events. `evidence-loss` also matches `evidence-lost`.
- `policy DIR --policy FILE [--baseline OLD] [--fail-on-unknown]` reads up to
  1 MiB of UTF-8 TOML. Optional `schema_version = "1"` precedes 1–100
  `[[rules]]` tables. Each rule has `subject = "model"` and an optional
  exact `id`. Results use one-based rule numbers. Each matching target is
  checked. No eligible target or usable evidence yields `unknown`.
  Conflicting claims or a reported value without any allowed origin block.
  For claims, omit `origin` or select one or more of `declared`, `parsed`
  and `observed`. See [policy schema](../../schemas/aibom-policy-v1.schema.json).

| require | relationship | Evidence |
| --- | --- | --- |
| `model.name`, `model.version`, `model.license_declared`, `model.model_type`, `model.base_model`, `model.library_name`, `model.pipeline_tag`, `model.architectures` | omit | Direct model claim |
| `dataset.license_declared`, `dataset.name`, `dataset.version` | `trained-on`, `evaluated-with` or `contains` | Direct dataset claim |
| `artifact.sha256` | `contains` | Verified SHA-256 observations per group, including implicit single-model selection. Optional origin must be `["observed"]`. Use verify with a model directory to rehash files. |
| `model.unchanged` | `derived-from` | Compare direct base ID sets with the baseline. Missing prior links yield unknown. Omit origin. |

To roll back, remove the analysis commands and Action inputs. Retain the original collected bundles and matching tool version.

## Version 1 commands

- `init --v2` creates a graph starter. Without the flag, init continues to
  produce v1 TOML for older integrations.
- `check PROJECT --json` uses check v2 for graph inputs. It returns subjects,
  explicit relationship count and the warning decision without hashing.
- `generate PROJECT --bundle DIR` accepts one or more distinct formats.
  The default is the configured format or CycloneDX 1.7. Do not pass legacy
  destination flags. An optional error report must be outside the bundle.
- `verify DIR [--model-directory PROJECT]` checks the committed bundle.
  `diff OLD_DIR NEW_DIR --json` compares canonical observations and claims.
  File-based diff still requires the same format.
- `migrate config OLD --output NEW` writes a new v2 file. Review the list of
  unassigned references and keep the old file. Select the new file explicitly
  with `--config` under the project root.
- `migrate bundle MANIFEST --output NEW_DIR [--output-root ROOT]` imports a
  verified legacy set into a new directory. Its policy is not assessed.
  `migrate inspect DIR` verifies the set and prints subjects, relationships
  and summary. Recollect the project to use its graph as a diff baseline.

To roll back, select the original config, generator and baseline together.
The older tool cannot read v2 configs or restore multi-model relationships.
The individual output rules below apply to legacy generation.

## Executable Decisions

- `ai-bom init` prepares a new config and `ai-bom check` inspects inputs.
- Command list and flag ownership: `ai-bom --version` reports the installed package version, and `ai-bom generate` generates an AI-BOM from one model directory.
- Exit-code taxonomy: numeric codes and warning-policy behavior are governed by
  [output and exit codes](output-and-exit-codes.md).
- Use the [summary schema](../contracts/summary-v1.md) matching the
  generation mode. Bundle summaries describe exports, coverage and policy
  separately. Single-file summaries carry `completeness_status`.
- Explicit flags override config. An explicit `--config` overrides discovery.
  Environment variables do not supply model settings.
- Runtime compatibility: Python 3.12 through 3.14.
- CLI adapter boundary: `argparse` may own argument parsing and exit-code translation, but application and domain layers must not import it.

## CLI Shape

```text
ai-bom --version
ai-bom completion <bash|powershell>
ai-bom init <model-directory> [--v2 [--model-id ID | --multi-model]] [--output <new-config-path|->]
ai-bom check <model-directory> [--json] [--explain] [shared input options]

ai-bom generate <model-directory> --bundle <directory> [--format <format>]...
  [--cache-dir <private-directory> [--refresh-cache]] [shared input options]
ai-bom verify <bundle> [--model-directory <model-directory>]
ai-bom review <bundle> [--baseline <bundle>] [--policy <rules.toml>] [--json]
ai-bom report <bundle> --output <file> [--format html|markdown|junit]

ai-bom generate <model-directory> --format <format> --format <format>
  [--format <format>] --output-dir <directory> [--error-report <path>]
  [shared input options] [--redaction <strict|off>]

ai-bom generate <model-directory>
  [--config <path>]
  [--format <cyclonedx-json-1.7|spdx-ai|spdx-json-3.0.1>]
  [--document-created <ISO-timestamp-with-timezone>]
  --output <path>
  --warning-report <path>
  [--summary <path|->]
  [--manifest <path>]
  [--error-report <path>]
  [--warnings <allow|fail> | --fail-on <CODE> ...]
  [--redaction <strict|off>]
  [--discover-artifacts | --no-discover-artifacts]
  [--max-artifact-matches <integer>]
  [--max-artifact-bytes <integer>]
  [--max-total-artifact-bytes <integer>]
  [--max-scan-entries <integer>]
```

### Configuration and preflight

`init` prints TOML to stdout by default and for `--output -`. The default
v1 starter checks only
regular, non-symlink root entries named `MODEL_CARD.md`, `uv.lock`,
`poetry.lock`, `Pipfile.lock`, `requirements.txt`, `requirements.lock`,
`conda-lock.yml` and `conda-lock.yaml`. It reads no contents. The template
enables bounded discovery and leaves model identity for the caller to fill in.
An explicit path must have an existing parent and is created exclusively.
Inside the project only the root `aibom.toml` may be created. An external
template must be placed inside the project before use.

`check` shares `--config`, `--format`, `--document-created`, discovery,
artifact limits and warning flags with `generate`. It uses strict redaction,
checks exporter prerequisites, resolves references and parses configured
dependency files. Artifact sizes come from file metadata. It writes no files
and cannot guarantee subsequent hashing, destination or BOM validation.
JSON output follows [the preflight contract](output-and-exit-codes.md#preflight).

`--fail-on CODE` replaces the config policy for the current invocation. Repeat
the flag for an OR across codes. Unknown codes and combining this flag with
`--warnings` return 20. A match returns 10 without suppressing any warnings
or preventing generation from committing its output set.

### Directory generation

Use two or three distinct explicit formats with `--output-dir`. The selected
formats override the configured default. The directory must be outside the
project. Its final path and output files may not be symlinks. Individual
`--output`, `--warning-report`, `--summary` and `--manifest` paths are
incompatible with this mode. Duplicates and conflicting flags return 20.
Unknown formats return 40. `--document-created` requires the compatible SPDX
format and applies only to that document.

Validate every selected exporter before collection. Each receives the same
evidence. Publish the set only after all mappings succeed. The summary is
written to `summary.json` with no stdout copy. Warnings still follow the
requested policy and exit 10 commits all outputs. See
[summary v2](../contracts/summary-v1.md#directory-summary-v2) and
[manifest v2](../contracts/output-manifest-v1.md#directory-manifest-v2).
`check` and the legacy Action mode take one format. The Action accepts
comma-separated formats in bundle mode.

### Single-format generation

CycloneDX JSON 1.7 is the default. Choose `spdx-ai` for the partial
AI preview or `spdx-json-3.0.1` with explicit document metadata for the
[compatibility mapping](../contracts/spdx-ai.md). Supply explicit output paths outside
the target model directory. Destinations must not overlap.
Overlapping output paths include identical resolved paths and parent-child
resolved paths.
When `--error-report` is provided, hard failures atomically replace that path
with an `ai-bom-error-report/v1` JSON envelope. The path must remain outside the
target model directory and must not overlap generated output paths. Successful
and warning-only generation removes any stale file at the requested path.
Missing required output arguments can still produce a report when the model
directory and all supplied destinations pass validation. Ambiguous arguments
and unsafe destinations leave previous files untouched. The report does not join the successful
output manifest and does not replace the summary or warning report.
The CLI writes a generation manifest for each successful output set. When
`--manifest` is omitted, the manifest defaults to `<summary>.manifest.json` for
file summaries and `<output>.manifest.json` when `--summary -` writes the summary
to stdout. The manifest records a run-unique generation id plus role, path,
size, and SHA-256 digest entries for every final JSON output in the set.
When `--config` is omitted, the CLI checks only `<model-directory>/aibom.toml`.
It does not search parent directories or alternate filenames. If that file does
not exist, the CLI uses inline defaults.
When `--format` is omitted, the discovered or explicit config file's
`[output].format` value is used. If neither CLI nor config declares a format,
`cyclonedx-json-1.7` is used as the current executable default.
When `--warnings` is omitted, the discovered or explicit config file's
`[warning_policy].missing_metadata` value is used. Config `warn` maps to the
executable `allow` behavior and config `fail` maps to the executable `fail`
behavior.
Discovered and explicit config files are validated against AI-BOM config schema
v1 before new final output files are written. After output-path validation
succeeds, the CLI preserves previous outputs until a new output set is ready
to commit. Config, collection, and export failures leave that previous set
unchanged. The Action wrapper separately removes stale requested outputs before
invoking the CLI and verifies the new manifest before exposing outputs.

## Optional metadata inspection

With [metadata switches](../contracts/config-v1.md#local-model-evidence)
enabled, check reads the same bounded sources as generate and reports
conflicts without computing artifact digests. Generate additionally verifies
that the header matches the file identity captured when hashing. The policy
flags apply to all metadata warnings. Generated BOMs carry the claims even
when a conflict triggers exit 10.

## Large project controls

`generate --hash-workers {1,2,3,4}` applies to single and directory output.
The default is 1. Invalid values exit 20. Parallel runs reserve artifact sizes
in selection order and process batches of at most the worker count. A changed
size after selection fails collection (30) before committing outputs.
Example: `ai-bom generate ./model --hash-workers 2 --output bom.json --warning-report warnings.json`.

Both check and generate stop dependency parsing at the first run overflow
(16 MiB, 10,000 packages or 50,000 package artifact hashes). They retain all
declared references and warn once with `DEPENDENCY_RUN_LIMIT_EXCEEDED`.
With `--fail-on DEPENDENCY_RUN_LIMIT_EXCEEDED` or `--warnings fail`, exit 10
still includes the report and any generated BOMs.

## Release review

```bash
ai-bom verify reports/manifest.json [--output-root reports] [--model-directory model] [--json]
ai-bom diff previous/bom.cdx.json current/bom.cdx.json [--fail-on-change artifact] [--json]
```

Both commands read only local files. Verification follows the
[manifest contract](../contracts/output-manifest-v1.md#offline-verification).
Compare two Generator BOMs of the same format. Supported mappings are
CycloneDX JSON 1.7, SPDX AI preview and the Generator SPDX 3.0.1 mapping.
Each JSON input is limited to 64 MiB. Duplicate JSON keys are rejected.

Compare artifact paths and hashes, sizes and selection patterns. Compare
declared references by kind and object identifier and model fields by key.
Compare model claims by field and source location. Compare packages by name,
cancel identical occurrences, and pair only a single remaining record on
each side. Different versions produce an update. Multiple remaining candidates
stay separate additions and removals. Ignore generated IDs, creation timestamps,
tool versions and elapsed time. Comparison reflects only evidence actually
carried by that exporter. It cannot infer changes to omitted inputs.

Repeat `--fail-on-change` to combine policies with OR. Without a policy,
successful comparisons exit 0 even when changes exist.

| Policy | Trigger |
| --- | --- |
| `any` | Any reported difference |
| `artifact` | Selected file added, removed or changed |
| `dependency` | Any package difference |
| `dependency-removal` | Unmatched old package |
| `reference` | Declared reference difference |
| `metadata` | Model field or claim difference |
| `evidence-loss` | Model field or claim removed, or known value becomes empty or NOASSERTION |

The JSON change list contains category, name and change type. Paired records
include changed field names. Packages include before and after versions.
Review these names locally before sharing reports.

## Review Blockers

- A command changes without updating help, examples, output, and exit-code expectations.
- JSON output exposes generated or existing file contents.
- Runtime compatibility changes without smoke validation.

## Artifact Overrides

See [artifact overrides](artifact-overrides.md) for discovery enable/disable flags,
config precedence, positive budget values, and hard ceilings.
