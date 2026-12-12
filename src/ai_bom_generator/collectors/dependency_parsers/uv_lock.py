from __future__ import annotations

from dataclasses import replace

from ai_bom_generator.collectors.dependency_parsers.common import (
    DependencyParseIssue,
    DependencyParseResult,
    ParserLimits,
    bounded_artifact_hashes,
    parse_artifact_hash,
    parse_result,
    source_revision,
)
from ai_bom_generator.collectors.dependency_parsers.toml_lock import iter_packages, load_lock
from ai_bom_generator.domain.dependency import (
    DependencyArtifactHash,
    DependencyPackage,
    DependencySourceEvidence,
)
from ai_bom_generator.domain.source_location import SourceLocation
from ai_bom_generator.security import Redactor


_UV_SOURCE_KEYS = ("registry", "git", "url", "path", "editable", "virtual")


def parse_uv_lock(
    payload: bytes,
    relative_path: str,
    redactor: Redactor,
    limits: ParserLimits,
) -> DependencyParseResult:
    document = load_lock(payload, "uv.lock")

    packages: list[DependencyPackage] = []
    issues: list[DependencyParseIssue] = []
    records = iter_packages(document, "uv.lock", limits, issues, version_required=False)
    for location, item, canonical_name, normalized_version in records:
        requirement = canonical_name
        if normalized_version:
            requirement = f"{canonical_name}=={normalized_version}"
        package_source = _uv_source(item.get("source"), location, redactor, issues)
        package_source = replace(
            package_source,
            artifact_hashes=_uv_artifact_hashes(item, location, redactor, issues, limits),
        )
        packages.append(
            DependencyPackage(
                name=canonical_name,
                version=normalized_version,
                requirement=redactor.redact_text(requirement),
                lockfile_format="uv",
                package_source=package_source,
                marker=None,
                extras=(),
                source=SourceLocation(path=relative_path, field=location, collector="dependency"),
            )
        )
    return parse_result(packages, issues)


def _uv_source(
    source: object,
    location: str,
    redactor: Redactor,
    issues: list[DependencyParseIssue],
) -> DependencySourceEvidence:
    if source is None:
        return DependencySourceEvidence(source_type="unknown")
    if not isinstance(source, dict):
        issues.append(DependencyParseIssue(f"{location}.source", "package source is not a table"))
        return DependencySourceEvidence(source_type="unknown")
    for key in _UV_SOURCE_KEYS:
        if key in source:
            value = source.get(key)
            if not isinstance(value, str):
                issues.append(
                    DependencyParseIssue(f"{location}.source.{key}", "source locator is not a string")
                )
                return DependencySourceEvidence(source_type=key)
            locator = redactor.redact_text(value)
            try:
                revision = source_revision(value) if key == "git" else None
            except ValueError:
                issues.append(DependencyParseIssue(f"{location}.source.{key}", "Git locator is invalid"))
                return DependencySourceEvidence(source_type=key)
            return DependencySourceEvidence(
                source_type=key,
                locator=locator,
                index=locator if key == "registry" else None,
                revision=redactor.redact_text(revision) if revision else None,
            )
    issues.append(DependencyParseIssue(f"{location}.source", "package source type is unsupported"))
    return DependencySourceEvidence(source_type="unknown")


def _uv_artifact_hashes(
    package: dict[str, object],
    location: str,
    redactor: Redactor,
    issues: list[DependencyParseIssue],
    limits: ParserLimits,
) -> tuple[DependencyArtifactHash, ...]:
    artifacts: list[tuple[str, object]] = []
    if "sdist" in package:
        artifacts.append((f"{location}.sdist", package.get("sdist")))
    if "wheels" in package:
        wheels = package.get("wheels")
        if isinstance(wheels, list):
            artifacts.extend((f"{location}.wheels[{index}]", item) for index, item in enumerate(wheels))
        else:
            issues.append(DependencyParseIssue(f"{location}.wheels", "wheels is not an array"))

    hashes: list[DependencyArtifactHash] = []
    for artifact_location, artifact in artifacts:
        if not isinstance(artifact, dict):
            issues.append(DependencyParseIssue(artifact_location, "artifact entry is not a table"))
            continue
        raw_hash = artifact.get("hash")
        if raw_hash is None:
            continue
        locator = artifact.get("url")
        if locator is not None and not isinstance(locator, str):
            issues.append(DependencyParseIssue(f"{artifact_location}.url", "artifact URL is not a string"))
            locator = None
        parsed_hash = parse_artifact_hash(raw_hash, locator, redactor)
        if parsed_hash is None:
            issues.append(DependencyParseIssue(f"{artifact_location}.hash", "artifact hash is invalid"))
            continue
        hashes.append(parsed_hash)
    return bounded_artifact_hashes(hashes, limits)
