from __future__ import annotations

from ai_bom_generator.collectors.references import (
    config_source,
    scalar_object_id,
    string_pairs,
)
from ai_bom_generator.config import LoadedConfig
from ai_bom_generator.domain.reference import DeclaredReference
from ai_bom_generator.domain.source_location import SourceLocation
from ai_bom_generator.domain.warning import Warning
from ai_bom_generator.errors import InvalidInputError
from ai_bom_generator.security import PathPolicy, Redactor

_KNOWN_MODEL_CARD = "MODEL_CARD.md"


def collect_model(
    config: LoadedConfig,
    policy: PathPolicy,
    warnings: list[Warning],
    redactor: Redactor,
) -> list[DeclaredReference]:
    model = config.get_table("model")
    discovered_model_card = _discover_model_card(policy, warnings)
    if not model:
        if discovered_model_card:
            return [
                DeclaredReference(
                    kind="model",
                    object_id="model",
                    values=(("model_card", discovered_model_card),),
                    source=SourceLocation(path=discovered_model_card, collector="model"),
                )
            ]
        if not any(warning.code == "MISSING_MODEL_METADATA" and warning.object_kind == "model" for warning in warnings):
            warnings.append(
                Warning(
                    code="MISSING_MODEL_METADATA",
                    severity="warning",
                    object_kind="model",
                    object_id="model",
                    message="No [model] metadata was declared.",
                    remediation="Add [model] metadata to the AI-BOM config.",
                )
            )
        return []

    object_id = scalar_object_id(model.get("name"), "model")
    values = dict(
        string_pairs(
            model,
            redactor,
            warnings,
            config,
            "model",
            "model",
            object_id,
            skip_keys={"model_card"},
        )
    )
    model_card = model.get("model_card")
    if model_card is not None:
        if not isinstance(model_card, str):
            raise InvalidInputError("[model].model_card must be a string path.", "config")
        resolved = policy.resolve_existing_file(model_card, required=True)
        values["model_card"] = policy.relative_to_root(resolved)
    elif discovered_model_card:
        values["model_card"] = discovered_model_card

    if not values:
        warnings.append(
            Warning(
                code="EMPTY_MODEL_METADATA",
                severity="warning",
                object_kind="model",
                object_id="model",
                message="[model] exists but contains no scalar metadata fields.",
                source=config_source(config, "model"),
                remediation="Declare at least a model name, version, or license_declared value.",
            )
        )
    return [
        DeclaredReference(
            kind="model",
            object_id=object_id,
            values=tuple(sorted(values.items())),
            source=config_source(config, "model"),
        )
    ]


def _discover_model_card(policy: PathPolicy, warnings: list[Warning]) -> str | None:
    candidate = policy.root / _KNOWN_MODEL_CARD
    source = SourceLocation(path=_KNOWN_MODEL_CARD, collector="model")
    if candidate.is_symlink():
        warnings.append(
            Warning(
                code="SKIPPED_SYMLINK",
                severity="warning",
                object_kind="model",
                object_id=_KNOWN_MODEL_CARD,
                message="Symlink model metadata file was skipped by default.",
                source=source,
                remediation="Use a real model metadata file inside the target root.",
            )
        )
        return None
    if not candidate.exists():
        return None
    try:
        resolved = candidate.resolve(strict=True)
    except OSError as exc:
        warnings.append(
            Warning(
                code="MISSING_MODEL_METADATA",
                severity="warning",
                object_kind="model",
                object_id=_KNOWN_MODEL_CARD,
                message=f"Known model metadata file could not be read: {_KNOWN_MODEL_CARD}: {exc}",
                source=source,
                remediation="Check the model metadata file or declare [model] metadata in config.",
            )
        )
        return None
    policy.ensure_inside_root(resolved)
    if not resolved.is_file():
        return None
    return policy.relative_to_root(resolved)
