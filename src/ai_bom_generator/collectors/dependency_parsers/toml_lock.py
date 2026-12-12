"""Shared TOML package records for uv and Poetry lockfiles."""
from collections.abc import Iterator
import tomllib
from typing import Any

from packaging.utils import InvalidName, canonicalize_name

from ai_bom_generator.collectors.dependency_parsers.common import (
    DependencyParseError,
    DependencyParseIssue,
    ParserLimits,
)


def load_lock(payload: bytes, filename: str) -> dict[str, Any]:
    try:
        return tomllib.loads(payload.decode("utf-8"))
    except ValueError as exc:
        raise DependencyParseError(f"{filename} is not valid UTF-8 TOML") from exc


def iter_packages(
    document: dict[str, Any],
    filename: str,
    limits: ParserLimits,
    issues: list[DependencyParseIssue],
    *,
    version_required: bool,
) -> Iterator[tuple[str, dict[str, Any], str, str | None]]:
    raw_packages = document.get("package")
    if not isinstance(raw_packages, list):
        raise DependencyParseError(f"{filename} does not contain a package array")
    limits.check_package_count(len(raw_packages))

    for index, item in enumerate(raw_packages):
        location = f"package[{index}]"
        if not isinstance(item, dict):
            issues.append(DependencyParseIssue(location, "package entry is not a table"))
            continue
        name = item.get("name")
        version = item.get("version")
        if not isinstance(name, str) or not name.strip():
            issues.append(DependencyParseIssue(location, "package name is missing or invalid"))
            continue
        if version_required and (not isinstance(version, str) or not version.strip()):
            issues.append(DependencyParseIssue(location, "package version is missing or invalid"))
            continue
        if version is not None and not isinstance(version, str):
            issues.append(DependencyParseIssue(location, "package version is not a string"))
            continue
        try:
            canonical_name = canonicalize_name(name, validate=True)
        except InvalidName:
            issues.append(DependencyParseIssue(location, "package name is not a valid Python distribution name"))
            continue
        yield location, item, canonical_name, (version.strip() or None) if version is not None else None
