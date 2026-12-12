# Warning taxonomy and report versions

`ARTIFACT_TRAVERSAL_LIMIT_EXCEEDED` is a warning-severity artifact warning:
directory enumeration exceeded the run-wide entry budget and no artifacts were
selected. Other declared evidence remains available; fail-on-warning still applies.

`SENSITIVE_CONFIG_KEY` indicates a sensitive key in accepted config metadata.
It uses warning severity and `config` object kind, with a value-free section/index
location. It participates in the normal summary warning count and fail-on-warning
policy, including when generated artifact redaction is off.

Status: Maintained guide

## Purpose

Warnings are machine-readable evidence gaps. They must be precise enough for CI
policy while staying small enough that users do not ignore them.

Legacy outputs use [warning report v1](../../schemas/aibom-warning-report-v1.schema.json).
Bundles use [warning report v2](../../schemas/aibom-warning-report-v2.schema.json)
in `reports/warnings.json`. Match each `warning_id` against
`reports/summary.json` → `matched_warning_ids` to identify policy matches.

## Warning Shape

- `code`
- `severity`
- `object_kind`
- `object_id`
- `source.path`
- `source.field`
- `message`
- `remediation`

## Categories

- Missing model metadata.
- Missing model artifact selection or matched artifact.
- Artifact pattern, single-file, or total-byte budget hit.
- Unsupported, malformed, partially parsed, or over-budget dependency files.
- Missing dataset license declaration.
- Missing optional prompt, eval, or training reference files.
- Unsupported config field.
- Unsupported or unresolved local Git metadata.
- Disabled redaction mode.
- Skipped symlink.

## Implemented Warning Codes

Use `--fail-on CODE` repeatedly with `check` or `generate` to select codes
that should cause exit 10. `check --json` groups counts in `warnings_by_code`.

| Code | Category | Fixture or test coverage |
| --- | --- | --- |
| `ARTIFACT_TRAVERSAL_LIMIT_EXCEEDED` | Entry budget exceeded and selection discarded. | Artifact traversal tests |
| `SENSITIVE_CONFIG_KEY` | Config contains a sensitive key. | Sensitive config tests |
| `MISSING_MODEL_METADATA` | No `[model]` metadata was declared. | `sparse-project` CLI tests |
| `EMPTY_MODEL_METADATA` | `[model]` exists without scalar metadata. | CLI empty model metadata warning test |
| `MISSING_ARTIFACT_SELECTION` | No artifact include patterns were declared and discovery was not enabled. | `sparse-project` CLI tests |
| `MISSING_ARTIFACT` | Include pattern or enabled discovery matched no artifact. | `missing-artifact` and artifact discovery CLI tests |
| `ARTIFACT_MATCH_LIMIT_EXCEEDED` | Include pattern matched more candidate paths than the configured match limit allows. | CLI artifact budget tests |
| `ARTIFACT_SIZE_LIMIT_EXCEEDED` | Selected artifact exceeded the active single-file byte limit. | CLI artifact budget tests |
| `ARTIFACT_TOTAL_SIZE_LIMIT_EXCEEDED` | Selected artifact would exceed the active total artifact byte limit. | CLI artifact budget tests |
| `UNSUPPORTED_DEPENDENCY_FORMAT` | Explicit dependency file uses a format that is not supported for package parsing. | CLI dependency format warning test |
| `DEPENDENCY_PARSE_FAILED` | Supported dependency file is unreadable or invalid as its declared UTF-8, JSON, TOML, or bounded YAML format. | CLI invalid uv.lock plus Poetry, Pipenv, and conda-lock parser tests |
| `DEPENDENCY_PARSE_PARTIAL` | Supported dependency file contains skipped directives or malformed entries while retaining valid packages. | CLI malformed requirements plus Poetry, Pipenv, and conda-lock parser tests |
| `DEPENDENCY_RUN_LIMIT_EXCEEDED` | Combined dependency bytes, package count or artifact hash count exceeded. This and later files retain references only. | Run budget tests |
| `DEPENDENCY_FILE_LIMIT_EXCEEDED` | Dependency file exceeds a fixed byte, logical-line, or package-count safety limit. | Dependency parser and CLI limit tests |
| `SKIPPED_SYMLINK` | Symlink artifact or metadata file skipped. | `symlink-escape` fixture family and CLI model-card symlink tests |
| `MISSING_PROMPTS_REFERENCE_FILE` | Optional prompt file reference could not be read. | `symlink-escape` CLI tests |
| `MISSING_EVALS_REFERENCE_FILE` | Optional eval file reference could not be read. | CLI stale eval/training reference test |
| `MISSING_TRAINING_REFERENCE_FILE` | Optional training file reference could not be read. | CLI stale eval/training reference test |
| `MODEL_METADATA_CONFLICT` | Comparable model fields disagree across sources. All claims are retained. | Model metadata tests |
| `MODEL_METADATA_INVALID` | Enabled source missing, unsupported, malformed or changed. | Model metadata tests |
| `MODEL_METADATA_LIMIT_EXCEEDED` | Enabled source exceeds a byte, count or depth budget. | Model metadata tests |
| `SHARD_INDEX_INVALID` | Shard index missing, invalid, unstable or unsafe. | Shard tests |
| `SHARD_MISSING` | Indexed file missing or inaccessible. | Shard tests |
| `SHARD_UNSELECTED` | Existing shard excluded from this model. | Shard tests |
| `SHARD_DUPLICATE` | Shard selected by several groups for one model. | Shard tests |
| `MISSING_DATASET_LICENSE` | Dataset license was absent or blank. | `secret-redaction` and warning-policy tests |
| `UNSUPPORTED_CONFIG_FIELD` | Non-scalar metadata/reference field ignored. | CLI unsupported structured config test |
| `REDACTION_DISABLED` | `--redaction off` was selected. | `secret-redaction` CLI tests |
| `SKIPPED_GIT_SYMLINK` | Git metadata symlink skipped. | CLI Git symlink warning tests; skipped on hosts without symlink support |
| `UNSUPPORTED_GIT_METADATA_FILE` | `.git` file skipped. | CLI Git metadata file warning test |
| `GIT_HEAD_UNREADABLE` | Git HEAD could not be read. | CLI Git HEAD unreadable warning test |
| `GIT_REF_UNRESOLVED` | Symbolic Git ref could not resolve to a commit, including oversized packed refs. | CLI Git ref tests |
| `GIT_HEAD_UNSUPPORTED` | Git HEAD format is unsupported. | CLI Git HEAD unsupported warning test |

## Severity

Both report schemas accept `warning` and `error`. Use the command exit code
for the enforcement result.

## Review Blockers

- A warning code is introduced without fixture or direct unit-test coverage.
- A warning is emitted only as terminal prose.
- A warning message claims legal, safety, or security conclusions.
