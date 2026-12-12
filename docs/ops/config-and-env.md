# Config and Environment

Status: Maintained guide

## Operational Contract

The caller supplies the model directory and output destinations. The
[project config](../cli/configuration.md) controls selection, metadata,
export format and warning policy. Graph configs (`"2"` and `"2.1"`) require
bundle generation. Config `"1"` also supports individual file outputs.

The CLI discovers only `<model-directory>/aibom.toml`. An explicit `--config`
selects the file instead. The loader validates the selected schema before
applying command-line overrides. The CLI does not read model settings from
environment variables. Normal generation requires no secrets.

The composite Action maps inputs to CLI arguments, resolves runner paths
against `GITHUB_WORKSPACE` and uses `RUNNER_TEMP` for its runtime, default
bundle and optional review report. See [Action inputs](../github-action/inputs-and-outputs.md).

## Owners

Ownership, support, retention, and recovery follow [maintainer policy](maintainer-policy.md).

## Validation

- Required validation names: VALIDATION.md
- Release blocker status: invalid config accepted as valid, secret-bearing config logged, or CLI/action config precedence drift blocks release.
- ADR 0005 rejects environment-variable configuration and broader automatic
  discovery. Explicit Action inputs preserve the CLI's documented precedence.
