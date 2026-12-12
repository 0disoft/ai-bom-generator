from __future__ import annotations

from ai_bom_generator.collectors.dependency_files import (
    DependencyBudget,
    DependencyFileLimitError,
    DependencyRunLimitError,
    DependencyParseError,
    detect_dependency_format,
    parse_dependency_file,
)
from ai_bom_generator.collectors.references import (
    collect_path_references,
    config_source,
)
from ai_bom_generator.config import LoadedConfig
from ai_bom_generator.domain.dependency import DependencyPackage
from ai_bom_generator.domain.reference import DeclaredReference
from ai_bom_generator.domain.warning import Warning
from ai_bom_generator.errors import InvalidInputError
from ai_bom_generator.security import PathPolicy, Redactor


def collect_dependencies(
    config: LoadedConfig,
    policy: PathPolicy,
    warnings: list[Warning],
    redactor: Redactor,
) -> tuple[list[DeclaredReference], list[DependencyPackage]]:
    items = config.get_array("dependencies")
    references = collect_path_references(
        "dependencies",
        config,
        policy,
        warnings,
        redactor,
        metadata_skip_keys={"parse"},
    )
    packages: list[DependencyPackage] = []
    budget = DependencyBudget()
    exhausted = False
    for index, (item, reference) in enumerate(zip(items, references, strict=True)):
        parse_enabled = item.get("parse", True)
        if not isinstance(parse_enabled, bool):
            raise InvalidInputError(f"dependencies[{index}].parse must be a boolean.", "config")
        values = dict(reference.values)
        relative_path = values.get("path")
        if exhausted or not parse_enabled or relative_path is None:
            continue

        dependency_format = detect_dependency_format(relative_path, item.get("type"))
        warning_source = config_source(config, f"dependencies[{index}].path")
        if dependency_format is None:
            warnings.append(
                Warning(
                    code="UNSUPPORTED_DEPENDENCY_FORMAT",
                    severity="warning",
                    object_kind="dependency",
                    object_id=relative_path,
                    message=f"Dependency file format is not supported for parsing: {relative_path}",
                    source=warning_source,
                    remediation=(
                        "Use type = \"uv\" for uv.lock, type = \"pip\" or \"requirements\" "
                        "for requirements files, type = \"conda-lock\" for unified conda-lock "
                        "YAML files, or set parse = false."
                    ),
                )
            )
            continue

        path = policy.root / relative_path
        try:
            result = parse_dependency_file(path, relative_path, dependency_format, redactor, budget=budget)
        except DependencyRunLimitError as exc:
            exhausted = True
            warnings.append(Warning(
                code="DEPENDENCY_RUN_LIMIT_EXCEEDED",
                severity="warning", object_kind="dependency", object_id=relative_path,
                message=f"{exc}. Packages from this and subsequent files were omitted.",
                source=warning_source,
                remediation="Split the project or set parse = false on lower-priority files.",
            ))
            continue
        except DependencyFileLimitError as exc:
            warnings.append(
                Warning(
                    code="DEPENDENCY_FILE_LIMIT_EXCEEDED",
                    severity="warning",
                    object_kind="dependency",
                    object_id=relative_path,
                    message=f"Dependency file was not parsed because a fixed safety limit was exceeded: {exc}",
                    source=warning_source,
                    remediation="Use a smaller lockfile or set parse = false while keeping the file reference.",
                )
            )
            continue
        except DependencyParseError as exc:
            warnings.append(
                Warning(
                    code="DEPENDENCY_PARSE_FAILED",
                    severity="warning",
                    object_kind="dependency",
                    object_id=relative_path,
                    message=f"Dependency file could not be parsed: {relative_path}: {redactor.redact_text(str(exc))}",
                    source=warning_source,
                    remediation="Fix the dependency file, choose the correct type, or set parse = false.",
                )
            )
            continue

        packages.extend(result.packages)
        if result.skipped_entries and result.first_issue:
            warnings.append(
                Warning(
                    code="DEPENDENCY_PARSE_PARTIAL",
                    severity="warning",
                    object_kind="dependency",
                    object_id=relative_path,
                    message=(
                        f"Skipped {result.skipped_entries} unsupported or malformed dependency entries or "
                        "evidence fields in "
                        f"{relative_path}; first issue at {result.first_issue.location}: "
                        f"{result.first_issue.reason}."
                    ),
                    source=warning_source,
                    remediation=(
                        "Replace unsupported directives with explicit PEP 508 entries or set parse = false "
                        "if only file-level evidence is required."
                    ),
                )
            )
    return references, packages
