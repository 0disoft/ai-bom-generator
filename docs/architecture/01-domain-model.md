# Domain Model

Status: Maintained guide

## Boundary

The domain model describes evidence that can be collected from a model project
directory and mapped into an AI/ML BOM. It must separate declared metadata,
observed files, derived hashes, missing metadata warnings, and generated output.

## Domain Objects

- Target project: caller-owned model directory.
- Model metadata: model card or manifest fields discovered from supported files.
- Model artifact: checkpoint, weight, or related file selected for digesting.
- Dependency evidence: explicit lockfile or dependency manifest reference.
- Dependency package: normalized package name, evidenced exact version or
  requirement expression, source format, marker, extras, source location, and
  one parser-neutral package-source evidence value parsed from a supported
  dependency file.
- Dependency source evidence: source type and optional locator, channel, index,
  platform, revision, and bounded artifact hashes. Missing fields stay absent;
  parsers do not infer them from package names or platform markers.
- Training reference: script path, commit reference, or declared training pipeline reference.
- Dataset reference: declared source, version, license, or provenance pointer; not dataset contents.
- Prompt reference: declared prompt template or prompt artifact pointer.
- Eval reference: declared evaluation dataset, run, metric, or artifact pointer.
- Subject: a model with a stable ID, owned artifact groups and typed relationships.
- Claims and observations: sourced values and measured evidence retained in the
  [bundle](../contracts/output-manifest-v1.md#portable-bundle-v3).
- Evidence ID: identity of normalized evidence, separate from a manifest digest.
- Projection: one subject's representation in a selected export format.
- BOM artifact: generated standards-backed output.
- Warning report: missing, ambiguous, unsupported, or incomplete metadata.

## Quality Attributes

- Maintainability: changes must preserve source-of-truth documents.
- Security: domain objects must not require private dataset contents or secrets.
- Operability: every warning should identify the affected object and source context.
- Determinism: domain objects should serialize in stable order for stable input.
