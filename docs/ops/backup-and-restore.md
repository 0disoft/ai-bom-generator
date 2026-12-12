# Backup and Restore

Status: Maintained guide

## Operational Contract

There is no hosted application database. Keep the full bundle, including
`manifest.json`, `evidence/`, `exports/` and `reports/`. After restoring it
to an empty directory, run `ai-bom verify ./restored.aibom`. Retain the
original model files and config separately if recollection is required.
An export cache can be rebuilt from the inputs.

Restore planning applies to release
artifacts, published packages, GitHub Action tags, documentation, and fixture
corpora used to validate deterministic BOM generation.

## Owners

Ownership, support, retention, and recovery follow [maintainer policy](maintainer-policy.md).

## Validation

- Required validation names: VALIDATION.md
- Release blocker status: inability to recreate release artifacts or validation fixtures blocks release.
Current support, retention, platform-enforcement limits, and recovery decisions
are maintained in [maintainer policy](maintainer-policy.md).
