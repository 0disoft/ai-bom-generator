from __future__ import annotations

from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from itertools import batched
from dataclasses import dataclass, field
import fnmatch
from functools import lru_cache
import os
from pathlib import Path

from ai_bom_generator.config import LoadedConfig
from ai_bom_generator.config.artifact_options import LIMIT_CEILINGS
from ai_bom_generator.domain.artifact import ModelArtifact, Ownership
from ai_bom_generator.domain.source_location import SourceLocation
from ai_bom_generator.domain.warning import Warning
from ai_bom_generator.errors import CollectorError, InvalidInputError
from ai_bom_generator.hashing import sha256_file_snapshot
from ai_bom_generator.security import PathPolicy


_MAX_ARTIFACT_MATCHES_PER_PATTERN = LIMIT_CEILINGS["matches_per_pattern"]
_MAX_ARTIFACT_SINGLE_FILE_BYTES = LIMIT_CEILINGS["single_file_bytes"]
_MAX_ARTIFACT_TOTAL_BYTES = LIMIT_CEILINGS["total_bytes"]
_MAX_VISITED_ENTRIES = LIMIT_CEILINGS["visited_entries"]
_DISCOVERED_ARTIFACT_PATTERNS = (
    "**/*.safetensors",
    "**/*.gguf",
    "**/*.bin",
    "**/*.pt",
    "**/*.pth",
    "**/*.ckpt",
    "**/*.onnx",
)
_DISCOVERED_ARTIFACT_EXCLUDES = (
    "**/.*/**",
    "**/.*",
    "**/.git/**",
    "**/__pycache__/**",
    "**/node_modules/**",
    "**/.venv/**",
    "**/venv/**",
    "**/dist/**",
    "**/build/**",
    "**/.cache/**",
    "**/.ruff_cache/**",
    "**/.mypy_cache/**",
)


@dataclass(frozen=True)
class _ArtifactPatternSpec:
    pattern: str
    source_field: str
    excludes: tuple[str, ...]
    discovery: bool


@dataclass
class _ArtifactPatternResult:
    spec: _ArtifactPatternSpec
    matches: list[Path] = field(default_factory=list)
    limit_exceeded: bool = False


class ArtifactTraversalLimit(Exception):
    pass


@dataclass
class ArtifactEstimate:
    count: int = 0
    total_bytes: int = 0
    header_paths: list[str] = field(default_factory=list)
    sizes: dict[str, int] = field(default_factory=dict)


@dataclass(frozen=True)
class _HashJob:
    path: Path
    relative: str
    size: int
    spec: _ArtifactPatternSpec


def _hash_job(job: _HashJob, config: LoadedConfig) -> ModelArtifact:
    snapshot = sha256_file_snapshot(job.path)
    if snapshot.size != job.size:
        raise CollectorError(f"Artifact size changed after selection: {job.relative}", "hash")
    return ModelArtifact(
        path=job.relative, size=snapshot.size, digest=snapshot.digest,
        digest_algorithm=snapshot.digest_algorithm, identity=snapshot.identity, selected_by=job.spec.pattern,
        source=_source(config, job.spec.source_field),
    )


def collect_artifacts(
    config: LoadedConfig, policy: PathPolicy, warnings: list[Warning],
    *, estimate: ArtifactEstimate | None = None, hash_workers: int = 1,
) -> list[ModelArtifact]:
    """In estimate mode record only selected sizes, never create unhashed evidence."""
    if not 1 <= hash_workers <= 4:
        raise InvalidInputError("Hash workers must be between 1 and 4.", "input")
    artifacts_config = config.get_table("artifacts")
    limits = artifacts_config.get("limits", {})
    match_limit = limits.get("matches_per_pattern", _MAX_ARTIFACT_MATCHES_PER_PATTERN)
    scan_limit = limits.get("visited_entries", _MAX_VISITED_ENTRIES)
    discovery = artifacts_config.get("discovery", False)
    if not isinstance(discovery, bool):
        raise InvalidInputError("[artifacts].discovery must be a boolean.", "config")

    includes = artifacts_config.get("include", [])
    if not includes and not discovery:
        warnings.append(
            Warning(
                code="MISSING_ARTIFACT_SELECTION",
                severity="warning",
                object_kind="artifact",
                object_id="artifacts",
                message="No model artifact include patterns were declared.",
                source=_source(config, "artifacts.include"),
                remediation="Add [artifacts].include patterns for model files to hash.",
            )
        )
        return []
    if not isinstance(includes, list) or any(not isinstance(item, str) for item in includes):
        raise InvalidInputError("[artifacts].include must be an array of strings.", "config")

    excludes = artifacts_config.get("exclude", [])
    if excludes and (not isinstance(excludes, list) or any(not isinstance(item, str) for item in excludes)):
        raise InvalidInputError("[artifacts].exclude must be an array of strings.", "config")

    include_patterns = [policy.validate_relative_glob(pattern, "[artifacts].include") for pattern in includes]
    discovery_patterns = list(_DISCOVERED_ARTIFACT_PATTERNS) if discovery else []
    exclude_patterns = [policy.validate_relative_glob(pattern, "[artifacts].exclude") for pattern in excludes]
    discovery_exclude_patterns = (
        exclude_patterns
        + [policy.validate_relative_glob(pattern, "[artifacts].discovery") for pattern in _DISCOVERED_ARTIFACT_EXCLUDES]
    )
    specs = _artifact_pattern_specs(
        include_patterns,
        discovery_patterns,
        exclude_patterns,
        discovery_exclude_patterns,
    )
    try:
        pattern_results = _scan_candidate_artifact_paths(policy.root, specs, match_limit, scan_limit)
    except OSError as exc:
        raise CollectorError(f"Could not scan artifact directory: {exc}", "artifact") from exc
    except ArtifactTraversalLimit:
        warnings.append(Warning(
            code="ARTIFACT_TRAVERSAL_LIMIT_EXCEEDED",
            severity="warning", object_kind="artifact", object_id="artifacts",
            message=f"Artifact scan exceeded {scan_limit} visited entries; no artifacts were selected.",
            source=_source(config, "artifacts"),
            remediation="Narrow the target directory or exclude unrelated subtrees.",
        ))
        return []

    selected: list[ModelArtifact] = []
    jobs: list[_HashJob] = []
    selected_paths: set[str] = set()
    selected_bytes = 0
    discovery_matched = False
    discovery_limit_hit = False
    for result in pattern_results:
        spec = result.spec
        if result.limit_exceeded:
            if spec.discovery:
                discovery_limit_hit = True
            warnings.append(
                Warning(
                    code="ARTIFACT_MATCH_LIMIT_EXCEEDED",
                    severity="warning",
                    object_kind="artifact",
                    object_id=spec.pattern,
                    message=(
                        "Artifact include pattern matched more than "
                        f"{match_limit} candidate paths after excludes: {spec.pattern}"
                    ),
                    source=_source(config, spec.source_field),
                    remediation="Use narrower artifact include patterns or add exclude patterns for non-model files.",
                )
            )
            continue
        if not result.matches:
            if spec.discovery:
                continue
            warnings.append(
                Warning(
                    code="MISSING_ARTIFACT",
                    severity="warning",
                    object_kind="artifact",
                    object_id=spec.pattern,
                    message=f"No artifact matched include pattern: {spec.pattern}",
                    source=_source(config, spec.source_field),
                    remediation="Check the artifact path or remove the include pattern.",
                )
            )
            continue
        if spec.discovery:
            discovery_matched = True
        for match in result.matches:
            try:
                if match.is_symlink():
                    warnings.append(
                        Warning(
                            code="SKIPPED_SYMLINK",
                            severity="warning",
                            object_kind="artifact",
                            object_id=match.as_posix(),
                            message="Symlink artifact was skipped by default.",
                            source=_source(config, spec.source_field),
                            remediation="Use a real file inside the target root.",
                        )
                    )
                    continue
                resolved = match.resolve(strict=True)
                policy.ensure_inside_root(resolved)
                if not resolved.is_file():
                    continue
                relative_path = policy.relative_to_root(resolved)
                if relative_path in selected_paths:
                    continue
                artifact_bytes = _artifact_size(resolved)
                if _artifact_exceeds_single_file_budget(
                    config,
                    warnings,
                    relative_path,
                    artifact_bytes,
                    spec.source_field,
                ):
                    continue
                if _artifact_exceeds_total_budget(
                    config,
                    warnings,
                    relative_path,
                    selected_bytes,
                    artifact_bytes,
                    spec.source_field,
                ):
                    continue
                if estimate is not None:
                    selected_paths.add(relative_path)
                    selected_bytes += artifact_bytes
                    if config.get_table("metadata").get("artifact_headers") and resolved.suffix.lower() in (".safetensors", ".gguf"):
                        estimate.header_paths.append(relative_path)
                    estimate.sizes[relative_path] = artifact_bytes
                    estimate.count = len(selected_paths)
                    estimate.total_bytes = selected_bytes
                    continue
                if hash_workers > 1:
                    jobs.append(_HashJob(resolved, relative_path, artifact_bytes, spec))
                    selected_paths.add(relative_path)
                    selected_bytes += artifact_bytes
                    continue
                snapshot = sha256_file_snapshot(resolved)
                if _artifact_exceeds_single_file_budget(
                    config,
                    warnings,
                    relative_path,
                    snapshot.size,
                    spec.source_field,
                ):
                    continue
                if _artifact_exceeds_total_budget(
                    config,
                    warnings,
                    relative_path,
                    selected_bytes,
                    snapshot.size,
                    spec.source_field,
                ):
                    continue
                selected_paths.add(relative_path)
                selected_bytes += snapshot.size
                selected.append(
                    ModelArtifact(
                        path=relative_path,
                        size=snapshot.size,
                        digest=snapshot.digest,
                        digest_algorithm=snapshot.digest_algorithm, identity=snapshot.identity,
                        selected_by=spec.pattern,
                        source=_source(config, spec.source_field),
                    )
                )
            except OSError as exc:
                raise CollectorError(f"Failed to collect artifact {match}: {exc}", "artifact") from exc
    if discovery and not discovery_matched and not discovery_limit_hit:
        warnings.append(
            Warning(
                code="MISSING_ARTIFACT",
                severity="warning",
                object_kind="artifact",
                object_id="artifacts.discovery",
                message="Artifact discovery did not match any default model artifact patterns.",
                source=_source(config, "artifacts.discovery"),
                remediation="Add explicit [artifacts].include patterns or place model artifacts under supported extensions.",
            )
        )
    if jobs:
        with ThreadPoolExecutor(max_workers=hash_workers) as pool:
            for batch in batched(jobs, hash_workers):
                futures = [pool.submit(_hash_job, job, config) for job in batch]
                selected.extend(future.result() for future in futures)
    return selected


def _artifact_pattern_specs(
    include_patterns: list[str],
    discovery_patterns: list[str],
    exclude_patterns: list[str],
    discovery_exclude_patterns: list[str],
) -> list[_ArtifactPatternSpec]:
    specs = [
        _ArtifactPatternSpec(pattern, "artifacts.include", tuple(exclude_patterns), False)
        for pattern in sorted(include_patterns)
    ]
    specs.extend(
        _ArtifactPatternSpec(pattern, "artifacts.discovery", tuple(discovery_exclude_patterns), True)
        for pattern in discovery_patterns
    )
    return specs


def _scan_candidate_artifact_paths(
    root: Path,
    specs: list[_ArtifactPatternSpec],
    match_limit: int | None = None,
    scan_limit: int | None = None,
) -> list[_ArtifactPatternResult]:
    match_limit = _MAX_ARTIFACT_MATCHES_PER_PATTERN if match_limit is None else match_limit
    scan_limit = _MAX_VISITED_ENTRIES if scan_limit is None else scan_limit
    results = [_ArtifactPatternResult(spec) for spec in specs]
    if not results:
        return results

    pending = [root]
    visited = 0
    while pending:
        current = pending.pop()
        # Enumerate incrementally: os.walk materializes an entire flat directory
        # before a caller can apply a budget. Do not retain arbitrary partial results.
        directories: list[Path] = []
        prefix = "" if current == root else current.relative_to(root).as_posix() + "/"
        with os.scandir(current) as iterator:
            for item in iterator:
                visited += 1
                if visited > scan_limit:
                    raise ArtifactTraversalLimit
                if item.is_dir(follow_symlinks=False):
                    directories.append(current / item.name)

                # Only retained matches need Path objects and a deterministic sort.
                relative = prefix + item.name
                for result in results:
                    if result.limit_exceeded or not _matches_glob(relative, result.spec.pattern):
                        continue
                    entry = current / item.name
                    if any(_matches_glob(relative, pat) for pat in result.spec.excludes):
                        continue
                    if len(result.matches) >= match_limit:
                        result.matches.clear()
                        result.limit_exceeded = True
                        continue
                    result.matches.append(entry)

        active_results = [result for result in results if not result.limit_exceeded]
        if not active_results:
            break
        pending.extend(sorted((
            directory
            for directory in directories
            if not all(
                _is_excluded_subtree(directory, root, result.spec.excludes)
                for result in active_results
            )
        ), reverse=True))

    for result in results:
        result.matches.sort()
    return results


def _artifact_exceeds_single_file_budget(
    config: LoadedConfig,
    warnings: list[Warning],
    relative_path: str,
    artifact_bytes: int,
    source_field: str,
) -> bool:
    limit = config.get_table("artifacts").get("limits", {}).get("single_file_bytes", _MAX_ARTIFACT_SINGLE_FILE_BYTES)
    if artifact_bytes > limit:
        warnings.append(
            Warning(
                code="ARTIFACT_SIZE_LIMIT_EXCEEDED",
                severity="warning",
                object_kind="artifact",
                object_id=relative_path,
                message=(
                    f"Artifact exceeds the {limit} byte "
                    f"single-file budget and was skipped: {relative_path} ({artifact_bytes} bytes)"
                ),
                source=_source(config, source_field),
                remediation="Select a smaller artifact or adjust the limit within the documented hard ceiling.",
            )
        )
        return True
    return False


def _artifact_exceeds_total_budget(
    config: LoadedConfig,
    warnings: list[Warning],
    relative_path: str,
    selected_bytes: int,
    artifact_bytes: int,
    source_field: str,
) -> bool:
    limit = config.get_table("artifacts").get("limits", {}).get("total_bytes", _MAX_ARTIFACT_TOTAL_BYTES)
    if selected_bytes + artifact_bytes > limit:
        warnings.append(
            Warning(
                code="ARTIFACT_TOTAL_SIZE_LIMIT_EXCEEDED",
                severity="warning",
                object_kind="artifact",
                object_id=relative_path,
                message=(
                    f"Artifact would exceed the {limit} byte total "
                    f"artifact budget and was skipped: {relative_path} "
                    f"({selected_bytes} selected bytes + {artifact_bytes} artifact bytes)"
                ),
                source=_source(config, source_field),
                remediation="Use narrower artifact patterns or run against a smaller staged artifact set.",
            )
        )
        return True
    return False


def _artifact_size(path: Path) -> int:
    try:
        return path.stat().st_size
    except OSError as exc:
        raise CollectorError(f"Failed to stat artifact {path}: {exc}", "artifact") from exc


def _is_excluded_subtree(path: Path, root: Path, excludes: tuple[str, ...]) -> bool:
    relative = path.relative_to(root).as_posix()
    return any(_matches_glob(relative, pattern) for pattern in excludes)


def _matches_glob(relative_path: str, pattern: str) -> bool:
    pattern_parts = _glob_parts(pattern)
    if not pattern_parts:
        return False
    path_parts = tuple(part for part in relative_path.replace("\\", "/").split("/") if part)

    if len(pattern_parts) == 2 and pattern_parts[0] == "**" and pattern_parts[1] != "**":
        return bool(path_parts) and fnmatch.fnmatchcase(path_parts[-1], pattern_parts[1])

    pattern_index = path_index = 0
    globstar = -1
    consumed = 0
    while path_index < len(path_parts):
        if pattern_index < len(pattern_parts):
            part = pattern_parts[pattern_index]
            if part == "**":
                globstar = pattern_index
                consumed = path_index
                pattern_index += 1
                continue
            if fnmatch.fnmatchcase(path_parts[path_index], part):
                path_index += 1
                pattern_index += 1
                continue
        if globstar < 0:
            return False
        # Retry the suffix after letting the latest ** consume one more segment.
        consumed += 1
        path_index = consumed
        pattern_index = globstar + 1

    return all(part == "**" for part in pattern_parts[pattern_index:])


@lru_cache(maxsize=512)
def _glob_parts(pattern: str) -> tuple[str, ...]:
    normalized = pattern.replace("\\", "/")
    if normalized.startswith("./"):
        normalized = normalized[2:]
    return tuple(part for part in normalized.split("/") if part)


def _source(config: LoadedConfig, field: str) -> SourceLocation:
    path = config.path.as_posix() if config.path else "<inline-defaults>"
    return SourceLocation(path=path, field=field)


def resolve_ownership(config: LoadedConfig, paths: Iterable[str], overlaps: list[dict] | None = None) -> Ownership:
    """Bind each selected file once, keeping every matching declaration."""
    if config.graph:
        models = config.graph["models"]
        groups = config.graph.get("artifacts", [])
    else:
        models = [{"id": "root"}]
        groups = [{"id": "weights", "owner": "root", "include": config.get_table("artifacts").get("include", [])}]
    ownership = {}
    for path in paths:
        members, matches = [], []
        for group in groups:
            if overlaps is None:
                if not any(_matches_glob(path, pat) for pat in group["include"]):
                    continue
            else:
                patterns = [pat for pat in group["include"] if _matches_glob(path, pat)]
                if not patterns:
                    continue
                matches.extend({"group": group["id"], "pattern": pat} for pat in patterns)
            members.append((group["owner"], group["id"]))
        if not members:
            if len(models) != 1:
                raise InvalidInputError("Cannot infer artifact owner.", "config")
            members.append((models[0]["id"], models[0]["id"]))
        ownership[path] = tuple(members)
        if overlaps is not None and len(matches) > 1:
            overlaps.append({"path": path, "matches": matches})
    return ownership
