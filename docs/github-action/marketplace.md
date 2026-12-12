# Marketplace listing

Status: Maintained guide

Published: [AI-BOM Generator](https://github.com/marketplace/actions/ai-bom-generator).
The September 2026 listing check covered v0.7.1. The example below targets
the [v1.9.0 release](https://github.com/0disoft/ai-bom-generator/releases/tag/v1.9.0).
Check the Marketplace page separately for its selected version.

## Listing contract

- Name: AI-BOM Generator (availability is checked by GitHub at publication).
- Description: Generate an AI/ML bill of materials with the ai-bom CLI.
- Branding: built-in `package` icon, blue background; no external image asset.
- Primary category: Code quality. Secondary category: Utilities.
- Support: <https://github.com/0disoft/ai-bom-generator/issues> and
  [maintainer policy](../ops/maintainer-policy.md); best effort, no SLA.
- Private security reports:
  <https://github.com/0disoft/ai-bom-generator/security/advisories/new>.
- Privacy: [local-input and privacy decision](../adr/0005-local-input-and-privacy-boundaries.md).
  No product telemetry. GitHub runner logs, tool installation traffic, and
  caller-authorized uploads are separate from product telemetry.

Describe CycloneDX JSON 1.7, the opt-in `spdx-json-3.0.1` mapping with
explicit authorship and creation time, and the partial `spdx-ai` preview. Do not
promise complete provenance, secret-free output, compliance, or vulnerability
assessment. Input/output names are governed by `action.yml` and checked against
[the contract](inputs-and-outputs.md). Artifact uploads are not a built-in
listing feature: use the explicit [caller step](artifact-upload.md).

## Install the released Action

```yaml
name: Generate AI-BOM
on: [push]
permissions:
  contents: read
jobs:
  bom:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7
      - id: ai-bom
        uses: 0disoft/ai-bom-generator@v1.9.0
        with:
          model-directory: .
          config: aibom.toml
          warnings: allow
          redaction: strict
```

The target repository supplies its own `aibom.toml` and declared model evidence.
The [v1.9.0 external smoke](https://github.com/0disoft/ai-bom-generator-action-smoke/actions/runs/48997695623)
uses an explicit SPDX configuration. It checks the bundle, evidence ID,
policy decision and exported model completeness.

## Publication and updates

Follow [GitHub's publication procedure](https://docs.github.com/en/actions/how-tos/create-and-publish-actions/publish-in-github-marketplace):
the owning account reviews/accepts the Marketplace Developer Agreement if
needed, checks name availability, selects categories and an immutable exact
release, and publishes it. Verify the public Marketplace page after saving:
a release being public alone is not listing evidence. Published immutable tags
retain their original README; documentation corrections reach the versioned
listing through a subsequent verified release, never by retargeting old tags.

For each update, require source CI and CodeQL, publish the immutable exact
release, run the clean external exact-version smoke, then promote the matching major tag (currently `v1`) and run
its consumer smoke. Update listing instructions only to that verified release.
The listing must never silently claim capabilities from unreleased `main`.
Rollback changes caller pins or the mutable channel only after verifying the
previous exact release; never rewrite immutable tags or delete package files.
