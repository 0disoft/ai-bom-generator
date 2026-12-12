# Performance Budget

Status: Maintained guide

## Contract

Performance budgets must track model-directory scan cost, artifact hashing cost,
memory usage while reading large model files, generated output size, and CI job
runtime.

Artifact collection defaults remain hard ceilings. Config and CLI may lower them
as documented in `docs/cli/artifact-overrides.md`:

- 1 MiB maximum config-file read size.
- 1,000 declared references across dependency, dataset, prompt, eval, and
  training sections.
- 256 artifact include patterns and 256 artifact exclude patterns.
- 256 candidate paths per include pattern after excludes.
- 16 GiB maximum single artifact size.
- 25 GiB maximum selected artifact bytes per run.

When a budget is hit, the collector emits a machine-readable warning and skips
the over-budget pattern or artifact. It does not fail the whole run unless the
configured warning policy treats warnings as failures.

Artifact discovery is config opt-in and reuses the same budgets. One top-down
tree walk evaluates all fixed default model-artifact patterns, and directories
excluded for every active pattern are pruned before descent. Candidate counts
remain bounded per pattern. A run may enumerate at most 100,000 directory entries
(files and directories, including excluded entries in an opened directory).
Incremental directory enumeration enforces this before materializing an unbounded
flat directory. Excluded subtrees are pruned before descent. If enumeration
exceeds the ceiling, all partial artifact matches are discarded and
`ARTIFACT_TRAVERSAL_LIMIT_EXCEEDED` is emitted. This avoids filesystem-order-based
partial selection. The limit bounds work and allocation, not wall-clock latency.

The synthetic tree regression contains 16 directories and 2,048 nonmatching files.
On the Windows/Python 3.12 local validation run it scanned 2,064 entries in 2.366
seconds with 355,047 traced allocation bytes (allocation tracing enabled).
This is a fixture baseline, not a hosted latency promise or a linear projection.
The 100,000-entry ceiling permits substantially larger caller trees while placing
an explicit finite cap on enumeration and pending-directory storage. Normal,
exact-limit, overflow, and partial-result-discard cases use smaller injected
limits to test the same boundary without creating 100,000 files on every CI run.

Persistent digest reuse is rejected: path, size, inode, and modification time do
not establish identical bytes. Rehashing is required for current evidence; an
external content-addressed immutable store can be used as caller-owned input.

Version 1.2 optionally caches strict model exports after collection, one
file per project, subject and format. Reads use the existing 64 MiB
report ceiling. The cache saves exporter work but still incurs hashing,
serialization, validation and local I/O. Small builds may see no speedup.
Composition loads up to 32 source bundles and keeps the combined graph
and exports in memory. Source artifact files are read only if a separate
verification specifies the model directory.

Config 2.1 per-model sources have a separate 32 MiB total read budget
per invocation, charged once per unique source including malformed reads.
Config JSON is capped at 1 MiB, card front matter at 64 KiB and index JSON
at 4 MiB with 4,096 distinct shard paths per index. The independent header
budget and artifact selection ceilings still apply.

Explicit dependency-file parsing has separate fixed limits:

- 4 MiB maximum dependency-file read size.
- 10,000 logical lines per requirements file.
- 5,000 parsed packages per dependency file.
- 256 distinct artifact hash records per parsed package.
- 128 metadata channels, 64 metadata platforms, and 64 nested YAML levels per
  conda-lock file. YAML aliases and duplicate mapping keys are rejected.
- 128 declared package sources and 64 nested JSON levels per Pipenv lockfile.
  Duplicate JSON keys are rejected.

When a per-file dependency limit is hit, the original file reference remains in the BOM,
no package components are emitted for that file, and the collector emits
`DEPENDENCY_FILE_LIMIT_EXCEEDED`. Artifact hash deduplication occurs before the
per-package limit is checked.

### Dependency run limits

Each check or generate run reserves up to 16 MiB across supported files
in declaration order, equivalent to four maximum-size files. The snapshot
reserves its initial size before reading, even if parsing later fails.
Unsupported formats, per-file byte rejections and `parse = false` consume
no input bytes. The collector accepts up to 10,000 packages and 50,000
artifact hash records after per-file deduplication, before cross-file merging.
These caps allow two full 5,000-package files with five hashes per package
on average, subject to input bytes. The first overflow emits one
`DEPENDENCY_RUN_LIMIT_EXCEEDED`. Only packages from earlier files survive.
The offending file can still consume one bounded parser workspace. All
references remain. These are collection limits, not process memory limits.

### Opt-in metadata inspection

The [config contract](../contracts/config-v1.md#local-model-evidence) bounds
header reads separately from hashing. Read in relative path order after
selection, including with parallel hashing. Limit header inspection to 64
files and 32 MiB total. Only digest and ordinary file identity checks cover
the complete artifact. Retain normalized claims only. Check skips hashing
and inspects enabled headers under the same limits.

## Required Evidence

The component-generation regression gate exercises 100, 500, and 1,000
explicit dataset components through config validation, collection, CycloneDX
mapping, schema validation, and committed JSON output. Each size uses three
uninstrumented runs for median wall-clock time and one separate traced run for
Python allocation peak, so memory instrumentation does not pollute latency.
The gate uses these intentionally low-noise ceilings:

| Components | Median time | Allocation peak |
| ---: | ---: | ---: |
| 100 | 2 seconds | 16 MiB |
| 500 | 4 seconds | 32 MiB |
| 1,000 | 8 seconds | 64 MiB |

These are regression tripwires, not throughput promises. CI runs the gate once
on Python 3.12; the existing test matrix continues to cover Python 3.13 and
3.14 compatibility. Tightening a ceiling requires repeated hosted evidence.
Optimization or validator caching requires a measured breach or a separately
recorded performance decision.

- Source of truth: docs/architecture/03-quality-attributes.md
- Merge-blocking validation: VALIDATION.md
- Related checklist: CHECKLIST.md

## v0.12 workload measurements and decisions

Run `uv run --python 3.12 python scripts/benchmark_workloads.py --check`
for the PR profile. Its ceiling pairs (seconds, traced MiB) cover a 16 MiB
file (3, 4), ten 1 MiB shards (3, 4), collection of sixteen 1 MiB files
with one and four workers (5, 10 each), 1,000 entries (5, 12), 100 packages
from uv.lock (5, 24), SPDX generation (6, 32) and dual generation (10, 64).
The export checks verify component counts after committing output.

Use `--full` instead of `--check` for the weekly and manual CI profile.
This local Linux CPython 3.12 comparison uses the v0.11 working tree and
v0.12 on synthetic inputs. Times are median seconds over three runs.
Peak MiB comes from a separate tracemalloc run and excludes OS caches.
Construction is outside the timed section. Sparse zero-filled files and
concurrent host activity limit comparisons with physical storage.

| Workload | Before s | After s | Before MiB | After MiB |
| --- | ---: | ---: | ---: | ---: |
| SHA-256 1 GiB | 0.548 | 0.572 | 2.01 | 1.01 |
| SHA-256 4 GiB | 2.176 | 2.217 | 2.01 | 1.01 |
| 10 × 8 MiB serial | 0.051 | 0.043 | 2.01 | 1.01 |
| 100 × 8 MiB serial | 0.514 | 0.431 | 2.02 | 1.02 |
| Scan 10,000 entries | 0.513 | 0.261 | 0.37 | 0.27 |
| Scan 100,000 entries | 5.146 | 2.561 | 2.46 | 2.52 |
| uv.lock 5,000 packages | 0.142 | 0.137 | 7.69 | 7.69 |
| SPDX 5,000 packages | 0.633 | 0.614 | 26.43 | 13.66 |
| SPDX + CycloneDX 5,000 packages | 19.434 | 2.386 | 39.60 | 24.62 |

- A reusable read buffer reduces peak hash allocations. Keep one worker
  by default. For 16 × 64 MiB files, actual collection took 0.547 s
  (1.06 MiB) with one worker and 0.145 s (4.10 MiB)
  with four. Work is submitted in ordered batches. No digest cache is used.
- The scan uses `**/*.bin`. Matching the final segment directly avoids
  recursive state per entry. Complex globs retain the general matcher.
- JSON staging batches encoder fragments around 64 Ki characters and
  hashes the emitted UTF-8 bytes including the final LF. A single large
  string can exceed a batch. Exporters still hold document objects in memory.
- With streaming but before the uniqueness change, dual output took
  17.398 s. Draft 7 uniqueness for object arrays can compare every pair.
  Distinct string `bom-ref` values prove inequality in one pass. All other
  cases delegate to the original keyword, and item validation still runs.
  The full profile measures performance without enforcing local timings.

## Review Blockers

- A change reads entire large artifacts into memory when streaming would preserve digest behavior.
- A change makes output order or runtime dependent on filesystem enumeration order.
- A change adds broad recursive scanning without include/exclude boundaries.
- A change weakens validation or hides skipped checks.
- A change lacks failure, recovery, security, performance, or test evidence where relevant.

## v1.5 release review and projection cache

A local CPython 3.12.16 comparison used one synthetic model, one artifact,
1,000 uv packages and one CycloneDX export. The baseline and current
directories contained identical copies of the same collected v1.4 bundle.
Compare v1.4 verify, policy with a model.name rule and baseline, and detailed
diff with v1.5 review using the same options. After warm-up, median in-process
CLI time across three trials dropped from 2.389 s to 1.073 s. Calls to
verified_contents fell from five to two and bundle JSON reads from 40 to 16.
Each additional listed projection costs one read per input.

A separate tracemalloc run covered one warm project_subject hit including
a new cache instance, fingerprinting, reading and checksum validation. Peak
additional traced bytes fell from 4,463,228 to 3,248,227. Collection, artifact
hashing and publication were outside this measurement. Cache files use compact
JSON. Component hashes live only for the current generation. These local
observations are workload-specific. The regression suite checks read counts,
cache invalidation and component reuse without host-dependent timing thresholds.
