# llmnav/1 module
# id=aibom.dependencies.files
# role=Detect approved dependency lockfile formats and parse a bounded, no-follow snapshot through format-specific parsers.
# owns=dependency format detection|bounded file snapshot|parser dispatch
# excludes=dependency solving|automatic file discovery
# search=parse dependency lockfile|detect requirements format|bounded lockfile read
# invariant=A dependency file is rejected if it exceeds configured limits or changes identity while its snapshot is being read.
# stability=contract
# /llmnav
from __future__ import annotations

from dataclasses import dataclass
from fnmatch import fnmatchcase
import os
from pathlib import Path
from typing import Callable, NamedTuple

from ai_bom_generator.collectors.dependency_parsers import (
    DependencyFileLimitError,
    DependencyParseError,
    DependencyParseIssue,
    DependencyParseResult,
    ParserLimits,
    parse_conda_lock,
    parse_pipenv_lock,
    parse_poetry_lock,
    parse_requirements,
    parse_uv_lock,
)
from ai_bom_generator.security import Redactor, open_binary_nofollow


MAX_DEPENDENCY_FILE_BYTES = 4 * 1024 * 1024
MAX_DEPENDENCY_PACKAGES = 5_000
MAX_REQUIREMENT_LINES = 10_000
MAX_ARTIFACT_HASH_RECORDS_PER_PACKAGE = 256
MAX_CONDA_LOCK_CHANNELS = 128
MAX_CONDA_LOCK_PLATFORMS = 64
MAX_CONDA_LOCK_YAML_DEPTH = 64
MAX_PIPENV_SOURCES = 128
MAX_PIPENV_JSON_DEPTH = 64


class DependencyRunLimitError(DependencyFileLimitError):
    pass


@dataclass
class DependencyBudget:
    remaining_bytes: int = 16 * 1024 * 1024
    remaining_packages: int = 10_000
    remaining_hashes: int = 50_000

    def reserve_bytes(self, size: int) -> None:
        if size > self.remaining_bytes:
            raise DependencyRunLimitError("dependency input byte budget exceeded")
        self.remaining_bytes -= size

    def accept(self, result: DependencyParseResult) -> None:
        packages = len(result.packages)
        hashes = sum(len(pkg.package_source.artifact_hashes) for pkg in result.packages)
        if packages > self.remaining_packages:
            raise DependencyRunLimitError("dependency package budget exceeded")
        if hashes > self.remaining_hashes:
            raise DependencyRunLimitError("dependency artifact hash budget exceeded")
        self.remaining_packages -= packages
        self.remaining_hashes -= hashes


DependencyPayloadParser = Callable[[bytes, str, Redactor, ParserLimits], DependencyParseResult]


class _DependencyFormat(NamedTuple):
    parser: DependencyPayloadParser
    aliases: tuple[str, ...]
    filenames: tuple[str, ...]


_FORMATS = {
    "uv": _DependencyFormat(parse_uv_lock, ("uv-lock", "uv.lock"), ("uv.lock",)),
    "poetry": _DependencyFormat(parse_poetry_lock, ("poetry-lock", "poetry.lock"), ("poetry.lock",)),
    "pipenv": _DependencyFormat(parse_pipenv_lock, ("pipfile-lock", "pipfile.lock"), ("pipfile.lock",)),
    "conda-lock": _DependencyFormat(
        parse_conda_lock,
        ("conda-lock.yml", "conda-lock.yaml"),
        ("conda-lock.yml", "conda-lock.yaml", "*.conda-lock.yml", "*.conda-lock.yaml"),
    ),
    "requirements": _DependencyFormat(
        parse_requirements,
        ("pip", "requirement", "requirements.txt"),
        ("requirements.lock", "requirements*.txt"),
    ),
}
_FORMAT_ALIASES = {alias: name for name, spec in _FORMATS.items() for alias in (name, *spec.aliases)}


def detect_dependency_format(relative_path: str, declared_type: object) -> str | None:
    if declared_type is not None:
        if not isinstance(declared_type, str):
            return None
        return _FORMAT_ALIASES.get(declared_type.strip().lower())

    filename = Path(relative_path).name.lower()
    for name, spec in _FORMATS.items():
        if any(fnmatchcase(filename, pattern) for pattern in spec.filenames):
            return name
    return None


def parse_dependency_file(
    path: Path,
    relative_path: str,
    dependency_format: str,
    redactor: Redactor,
    *, budget: DependencyBudget | None = None,
) -> DependencyParseResult:
    payload = _read_bounded_snapshot(path, budget)
    spec = _FORMATS.get(dependency_format)
    if spec is None:
        raise DependencyParseError(f"Unsupported dependency format: {dependency_format}")
    result = spec.parser(payload, relative_path, redactor, _parser_limits())
    if budget is not None:
        budget.accept(result)
    return result


def _parser_limits() -> ParserLimits:
    return ParserLimits(
        max_packages=MAX_DEPENDENCY_PACKAGES,
        max_requirement_lines=MAX_REQUIREMENT_LINES,
        max_artifact_hashes_per_package=MAX_ARTIFACT_HASH_RECORDS_PER_PACKAGE,
        max_conda_lock_channels=MAX_CONDA_LOCK_CHANNELS,
        max_conda_lock_platforms=MAX_CONDA_LOCK_PLATFORMS,
        max_conda_lock_yaml_depth=MAX_CONDA_LOCK_YAML_DEPTH,
        max_pipenv_sources=MAX_PIPENV_SOURCES,
        max_pipenv_json_depth=MAX_PIPENV_JSON_DEPTH,
    )


def _read_bounded_snapshot(path: Path, budget: DependencyBudget | None = None) -> bytes:
    try:
        with open_binary_nofollow(path) as handle:
            before = os.fstat(handle.fileno())
            if before.st_size > MAX_DEPENDENCY_FILE_BYTES:
                raise DependencyFileLimitError(
                    f"dependency file exceeds the {MAX_DEPENDENCY_FILE_BYTES} byte read limit"
                )
            if budget is not None:
                budget.reserve_bytes(before.st_size)
            payload = handle.read(before.st_size)
            after = os.fstat(handle.fileno())
    except DependencyFileLimitError:
        raise
    except OSError as exc:
        raise DependencyParseError("dependency file could not be read") from exc

    before_identity = (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns, before.st_ctime_ns)
    after_identity = (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns, after.st_ctime_ns)
    if len(payload) != before.st_size or before_identity != after_identity:
        raise DependencyParseError("dependency file changed while it was being read")
    return payload


__all__ = [
    "DependencyBudget",
    "DependencyRunLimitError",
    "DependencyFileLimitError",
    "DependencyParseError",
    "DependencyParseIssue",
    "DependencyParseResult",
    "detect_dependency_format",
    "parse_dependency_file",
]
