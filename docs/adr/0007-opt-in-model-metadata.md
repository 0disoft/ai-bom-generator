# Local model metadata consent and provenance

Status: Accepted for v0.13.0

## Decision

Extend ADR 0005 for caller-owned inputs. By default a model card is a path.
Only explicit booleans in the selected TOML enable reading selected artifact
headers, root config.json or the existing model card's leading YAML block.
These are evidence sources. They cannot configure the tool or select more
files. Do not load weights, execute model code, resolve identifiers, access
the network, copy card prose, tensor names or arbitrary metadata to outputs.
Use the allowlist and budgets in the config contract. Apply strict masking to
extracted values even when declared evidence redaction has been disabled.

Retain normalized claims in memory for one invocation. Preserve every source
and mark disagreements without choosing a winner. Include claims in caller-owned
BOMs only. Warnings contain locations and fixed reasons. Treat local identifiers
as potentially private even after masking. The caller controls output retention.

## Config 2.1 extension

In v1.4, explicit paths inside `[models.metadata]` also grant scoped
consent for local config JSON, model card front matter and a Safetensors
index. The original boolean switches retain their existing meaning.
A valid index allows a bounded presence check of relative shard paths.
It cannot authorize reading their contents. Keep only index provenance,
digest, counts, state and bounded warning diagnostics. Versions 1 and 2
never activate these nested inputs.

## Failure and recovery

Reject invalid switches as configuration errors. Warn and omit a malformed
or over-budget source, preserving hashes. Never combine metadata with a
different hash snapshot. Preflight inspects enabled sources without hashing.
Use warning policies to gate downstream consumption. Disable individual
switches or remove the table to restore prior reads. Regenerate and replace
previous outputs after correcting inputs. Existing marker rules still apply.

## Validation

Exercise default isolation, damaged headers, bounded reads, symlinks, masking,
conflicts, all three exporters and warning policies in the standard test matrix.
