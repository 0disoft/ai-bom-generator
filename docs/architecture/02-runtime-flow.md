# Runtime Flow

Status: Maintained guide

## Boundary

Runtime flow covers one local CLI invocation or one GitHub Action job that wraps
the CLI. It does not include hosted registry workflows, long-running daemons, or
model serving.

## Collection and generation

1. Parse command arguments or GitHub Action inputs.
2. Resolve the target model directory and explicit or discovered config path.
3. Validate config shape and warning policy.
4. Collect declared model metadata, dependency file references, prompt, dataset,
   eval, and training-code references from discovered or explicit config. Parse
   explicitly declared supported Python, Poetry 2.x, Pipenv specification 6,
   and conda-lock dependency
   files into package evidence without resolving dependencies or solving
   environments.
   Select model artifacts from explicit include/exclude patterns and
   config-enabled artifact discovery defaults.
5. Apply dependency budgets and [bounded artifact limits](../cli/artifact-overrides.md).
6. Hash selected model artifacts through one open file descriptor and reject
   artifacts that change before hashing completes.
7. Build claims, observations and relationships for the selected subjects.
8. For bundles, project each requested subject and format. A private export
   cache can reuse unchanged projections after hashing the inputs.
9. Validate the outputs and publish the evidence, exports and reports.
   The manifest commits the set. Legacy destinations use their own
   [manifest versions](../contracts/output-manifest-v1.md).
10. Return the generation decision. A policy block can leave a valid bundle.

## Other entry points

- `check` stops before hashing or export. It reports the expected workload.
- `compose` reads verified collections and maps their IDs into one graph.
- `review` verifies the current collection and optional baseline, then
  combines generation, comparison and rule decisions. The Action runs this
  step after bundle generation.
- `report` renders HTML, Markdown or JUnit locally. `inspect --mapping`
  checks field retention in exported BOMs.
- `verify --recollect` compares a fresh collection from caller-supplied
  inputs. `attest` creates an unsigned statement. `verify --statement`
  checks the statement against the bundle without authenticating a signer.

## Quality Attributes

- Maintainability: changes must preserve source-of-truth documents.
- Security: runtime output must avoid embedding full private source files.
- Operability: CI users must be able to decide whether warnings fail the job.
- Recovery: failures should name the input, collector, or exporter stage that failed.
