# Output Manifest Contracts

Status: Accepted contract

## Purpose

The output manifest is the commit marker for one generated output set. It lets
local automation and the GitHub Action reject stale or interrupted output sets
without guessing from filenames alone.

Select the contract by output mode, independently of the input config.

| Generation mode | Public schema |
| --- | --- |
| Portable bundle and default Action | [v3](../../schemas/aibom-output-manifest-v3.schema.json) · [bundle details](#portable-bundle-v3) |
| Legacy `--output-dir` | [v2](../../schemas/aibom-output-manifest-v2.schema.json) |
| Individual output files | [v1](../../schemas/aibom-output-manifest-v1.schema.json) |

The following fields describe the single-file v1 contract.

## Fields

- `schema_version`
- `generation_id`
- `status`
- `files[].role`
- `files[].path`
- `files[].sha256`
- `files[].size_bytes`

## Semantics

- `generation_id` is a run-unique identifier for one output set.
- `status` is `committed` only after all referenced generated JSON files have
  been staged and replaced.
- `files` contains one entry per generated JSON output file, excluding the
  manifest itself.
- Consumers should verify every expected role by path, size, and SHA-256 digest
  before using summary-derived automation outputs.
- Stable destination-adjacent lock files serialize the final replacement phase
  for writers that share any generated output path, even when their manifest
  paths differ. Locks are acquired in canonical path order, ownership is
  released by the OS when a process exits, and the coordination lock files
  persist so replacing an inode cannot split future lock ownership.
- A handled replacement failure restores the previously committed output set.
  Generation failures before commit leave existing outputs untouched.

## Directory manifest v2

`--output-dir` writes `manifest.json` last, using
`schemas/aibom-output-manifest-v2.schema.json`. The same locking, rollback
and digest rules apply. Each BOM entry has role `bom` and a distinct `format`.
Verify the set of formats against the request and match paths to summary v2.
There is exactly one `warning_report` and one `summary` entry. Only the files
listed in the committed manifest are current. Changing the selection can
leave unrequested files from earlier runs in the directory. The CLI never
clears the directory. Single-format generation and Action verification use v1.

## Review Blockers

- Manifest fields change without updating CLI, Action, and fixture contracts.
- A consumer trusts BOM, warning-report, or summary files without matching the
  manifest when transaction-level confidence is required.
- The manifest embeds source file contents or secrets.

## Offline verification

`ai-bom verify` accepts a committed v1 or v2 manifest up to 256 KiB. A v1
summary is optional when it was sent to stdout. Check unique roles, paths,
format labels, sizes, SHA-256 and parsed file structure. Compare artifact
inventories across formats and check summary counts, warnings and paths.
The CLI uses the bundled CycloneDX and preview schemas and local structural
checks for compatible SPDX. Full upstream validation stays in CI.

Paths are bounded by the manifest directory unless the caller explicitly
selects another trusted `--output-root` for split destinations. Generated
absolute paths must still refer to the original locations. Reject traversal,
symlinks and duplicate destinations. JSON members are limited to 64 MiB each.
Optional `--model-directory` rehashes listed relative artifact paths once
within existing 16 GiB per-file and 25 GiB total limits. It does not discover
new files or reread metadata, lockfiles or reference contents. A manifest
is mutable. A successful result does not establish authenticity or signature
validity. Restore a known-good set or regenerate from trusted inputs on failure.

## Portable bundle v3

The commit marker is `manifest.json` with schema `ai-bom-output-manifest/v3`.
Paths are relative to the bundle, with fixed role locations and one export
per subject and selected format. Only listed files are members. Copy the
whole set to a fresh directory, excluding lock files. Use a trusted manifest
when origin matters. Integrity verification does not prove authorship.

| Path | Meaning |
| --- | --- |
| `evidence/graph.json` | Subject and component IDs, revisions, ownership, relationships and optional coverage profile |
| `evidence/claims.json` | Typed values, origin, source, status and claim ID |
| `evidence/observations.json` | Occurrences, content digests, package evidence, Git and generation observations |
| `exports/<subject>/<filename>` | Selected standard projection, bound to the evidence ID |
| `reports/identities.json` | Original exporter IDs mapped to scoped IDs by export path |
| `reports/summary.json` | Generation, policy, coverage, counts, export paths and projection limits |
| `reports/warnings.json` | Warning report v2 |

The evidence ID hashes the UTF-8 JSON object with keys graph, claims and
observations, each containing its full document. Use sorted object keys,
compact separators, literal Unicode, no terminating newline and the stored
array order. The writer orders graph records by their canonical SHA-256.
Run IDs, selected output formats, machine-specific output paths and warning
decisions are excluded. A content ID uses SHA-256 of artifact bytes. One
content digest may occur under multiple paths or owners.

The reader checks byte counts and hashes before decoding, validates contracts,
checks subject binding and artifact agreement, and optionally rehashes the
model files. Imported sets retain earlier BOMs and the original generation ID.
They have no inferred ID mapping or comparison baseline.
