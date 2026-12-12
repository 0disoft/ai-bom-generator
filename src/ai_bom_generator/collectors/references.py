from __future__ import annotations

from typing import Any

from ai_bom_generator.config import LoadedConfig
from ai_bom_generator.domain.reference import DeclaredReference
from ai_bom_generator.domain.source_location import SourceLocation
from ai_bom_generator.domain.warning import Warning
from ai_bom_generator.errors import InvalidInputError
from ai_bom_generator.security import PathPolicy, Redactor


def collect_path_references(
    section: str,
    config: LoadedConfig,
    policy: PathPolicy,
    warnings: list[Warning],
    redactor: Redactor,
    optional_paths: bool = False,
    metadata_skip_keys: set[str] | None = None,
) -> list[DeclaredReference]:
    items = config.get_array(section)
    references: list[DeclaredReference] = []
    for index, item in enumerate(items):
        source = config_source(config, f"{section}[{index}]")
        raw_path_field = None
        if item.get("path"):
            raw_path_field = "path"
        elif item.get("artifact"):
            raw_path_field = "artifact"
        raw_path = item.get(raw_path_field) if raw_path_field else None
        object_id_source = item["id"] if config.graph else item.get("name") or item.get("type")
        object_id = scalar_object_id(object_id_source, f"{section}-{index}")
        values = string_pairs(
            item,
            redactor,
            warnings,
            config,
            f"{section}[{index}]",
            _singular_kind(section),
            object_id,
            skip_keys={"path", "artifact", *(metadata_skip_keys or set())},
        )
        if raw_path:
            if not isinstance(raw_path, str):
                raise InvalidInputError(f"{section}[{index}] path must be a string.", "config")
            try:
                resolved = policy.resolve_existing_file(raw_path, required=not optional_paths)
                normalized_path = policy.relative_to_root(resolved)
                merged = dict(values)
                merged["path"] = normalized_path
                if raw_path_field == "artifact":
                    merged["artifact"] = normalized_path
                values = tuple(sorted(merged.items()))
                if object_id_source is None:
                    object_id = normalized_path
            except InvalidInputError:
                if optional_paths:
                    warnings.append(
                        Warning(
                            code=f"MISSING_{section.upper()}_REFERENCE_FILE",
                            severity="warning",
                            object_kind=section,
                            object_id=str(item.get("name", raw_path)),
                            message=f"Declared {section} file could not be read: {raw_path}",
                            source=source,
                            remediation="Check the path or remove the stale reference.",
                        )
                    )
                    continue
                else:
                    raise
        references.append(DeclaredReference(kind=_singular_kind(section), object_id=object_id, values=values, source=source))
    return references


def collect_named_references(
    section: str,
    config: LoadedConfig,
    warnings: list[Warning],
    redactor: Redactor,
) -> list[DeclaredReference]:
    items = config.get_array(section)
    references: list[DeclaredReference] = []
    for index, item in enumerate(items):
        object_id = scalar_object_id(item["id"] if config.graph else item.get("name"), f"{section}-{index}")
        values = string_pairs(
            item,
            redactor,
            warnings,
            config,
            f"{section}[{index}]",
            _singular_kind(section),
            object_id,
        )
        if section == "datasets" and not str(item.get("license_declared", "")).strip():
            warnings.append(
                Warning(
                    code="MISSING_DATASET_LICENSE",
                    severity="warning",
                    object_kind="dataset",
                    object_id=object_id,
                    message="Dataset license was not declared.",
                    source=config_source(config, f"{section}[{index}].license_declared"),
                    remediation="Add license_declared or NOASSERTION to the dataset reference.",
                )
            )
        references.append(DeclaredReference(kind=_singular_kind(section), object_id=object_id, values=values, source=config_source(config, f"{section}[{index}]")))
    return references


def string_pairs(
    data: dict[str, Any],
    redactor: Redactor,
    warnings: list[Warning],
    config: LoadedConfig,
    source_prefix: str,
    object_kind: str,
    object_id: str,
    skip_keys: set[str] | None = None,
) -> tuple[tuple[str, str], ...]:
    skip = skip_keys or set()
    pairs: list[tuple[str, str]] = []
    for key, value in data.items():
        if key in skip:
            continue
        if _is_scalar(value):
            pairs.append((str(key), str(redactor.redact_key_value(str(key), str(value)))))
        else:
            warnings.append(
                Warning(
                    code="UNSUPPORTED_CONFIG_FIELD",
                    severity="warning",
                    object_kind=object_kind,
                    object_id=object_id,
                    message=f"Unsupported non-scalar config field was ignored: {source_prefix}.{key}",
                    source=config_source(config, f"{source_prefix}.{key}"),
                    remediation="Use a scalar string, number, or boolean value until structured fields are supported.",
                )
            )
    return tuple(sorted(pairs))


def _is_scalar(value: object) -> bool:
    return isinstance(value, (str, int, float, bool))


def scalar_object_id(value: object, fallback: str) -> str:
    if _is_scalar(value):
        return str(value)
    return fallback


def config_source(config: LoadedConfig, field: str) -> SourceLocation:
    path = config.path.as_posix() if config.path else "<inline-defaults>"
    return SourceLocation(path=path, field=field)


def _singular_kind(section: str) -> str:
    return {
        "dependencies": "dependency",
        "datasets": "dataset",
        "prompts": "prompt",
        "evals": "eval",
        "training": "training",
    }.get(section, section)


def ensure_unique_reference_ids(references: list[DeclaredReference]) -> None:
    seen: dict[tuple[str, str], DeclaredReference] = {}
    for reference in references:
        key = (reference.kind, reference.object_id)
        previous = seen.get(key)
        if previous is not None:
            raise InvalidInputError(
                "Duplicate reference identity would create duplicate CycloneDX bom-ref "
                f"{reference.kind}:{reference.object_id}. "
                f"First declared at {previous.source.field}; duplicate declared at {reference.source.field}.",
                "config",
            )
        seen[key] = reference
