# CycloneDX JSON 1.7 Mapping Notes

Status: Maintained guide

## Purpose

CycloneDX JSON 1.7 is the first implemented exporter because official JSON
schema validation can become an early contract test. This document records the
mapping constraints that must stay true as the exporter matures.

## Mapping Principles

- Map from normalized evidence, not directly from filesystem collectors.
- Preserve whether a value is declared, observed, or derived.
- Use SHA-256 digests for selected model artifacts.
- Represent missing metadata as warnings, not fabricated BOM fields.
- Keep prompt, dataset, eval, and model-card contents out of generated summaries.
- Map collected local Git HEAD/ref/commit evidence into `ai-bom:git:*`
  properties without reading Git metadata from the exporter.
- Map configured producer generation provenance to
  `ai-bom:generation-marker:path` and
  `ai-bom:generation-marker:sha-256` model properties without exposing the raw
  generation value.
- Map parsed dependency packages to `library` components. Emit `version`
  only for exact pins or lockfile versions, and preserve requirement, marker,
  extras, source path, source type, locator, channel, index, platform, revision,
  artifact hashes, and lockfile format as `ai-bom:dependency:*` properties.
  Artifact evidence uses deterministic indexed property names such as
  `ai-bom:dependency:artifact:0:hash` and the matching optional `:locator`.

## Standard fields in v0.11.0

- Map declared model `version`, `description` and `publisher` to component
  fields. Map `task`, `architecture_family` and `model_architecture` to
  `modelCard.modelParameters`. Keep the local card as a project-relative
  `model-card` external reference. No card contents are read.
- Emit a PyPI PURL only for a package with a valid name and public version
  whose registry explicitly points to `https://pypi.org/simple` (optional
  trailing slash). Omit it for direct URLs, private or unspecified indexes,
  local versions and unversioned requirements.
- Keep SHA-256/384/512 distribution hashes on their corresponding HTTPS
  external references. Skip promotion of ambiguous, credentialed, redacted
  or query-bearing locations and conflicting digests. Preserve all original
  indexed evidence under the configured redaction policy. No distribution
  hash is assigned to the entire library.

## Required Fixtures

- Complete model project.
- Sparse model project.
- Invalid config.
- Missing artifact.
- Secret redaction.
- Symlink escape.
- Exporter schema failure.

## Schema Source

The official CycloneDX 1.7 JSON schema is vendored under
`src/ai_bom_generator/exporters/cyclonedx_json/schema/` together with its
upstream license file. Runtime exporter validation uses that vendored schema.

## Approval Criteria

- Generated CycloneDX JSON validates against the vendored official schema.
- Golden fixtures are deterministic.
- Warning report and JSON summary stay consistent with the BOM output.
- Mapping docs identify any field that is declared rather than independently verified.
- Git commit properties appear only when the collector resolved a detached HEAD
  or symbolic ref to a 40-character commit value.

## Review Blockers

- The exporter reads files directly instead of consuming normalized evidence.
- The exporter implies legal license conclusions or compliance approval.
- The exporter passes schema validation but loses warning or source-location context.
