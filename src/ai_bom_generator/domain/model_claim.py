from collections.abc import Iterable
from dataclasses import dataclass, replace
import json

from ai_bom_generator.domain.source_location import SourceLocation
from ai_bom_generator.domain.warning import Warning


ALIASES = {"architecture": "model_type", "license": "license_declared"}
COMPARABLE = ("model_type", "architectures", "library_name", "pipeline_tag", "license_declared", "base_model")
LIST_FIELDS = ("architectures", "base_model")


def canonical_field(field: str) -> str:
    return ALIASES.get(field, field)


def comparison_key(field: str, value: object) -> str | None:
    """Compare list-valued fields as sets without changing their reported order."""
    if isinstance(value, str):
        value = value.strip()
    if value in ("", "NOASSERTION", [], {}):
        return None
    if field in LIST_FIELDS:
        if isinstance(value, str):
            value = value.split(",")
        if isinstance(value, (list, tuple)) and all(isinstance(v, str) for v in value):
            value = sorted({v.strip() for v in value})
    encoded = json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False)
    return None if "REDACTED" in encoded else encoded


def conflicting_fields(items: Iterable[tuple[str, object]]) -> set[str]:
    # Tensor inventories and encoding details are local to a shard.
    values: dict[str, set[str]] = {}
    for name, value in items:
        field = canonical_field(name)
        if field in COMPARABLE and (key := comparison_key(field, value)) is not None:
            values.setdefault(field, set()).add(key)
    return {key for key, items in values.items() if len(items) > 1}


@dataclass(frozen=True, order=True)
class ModelClaim:
    field: str
    value: str
    origin: str
    source: SourceLocation
    conflict: bool = False
    subject: str = ""
    original: tuple[str, ...] = ()

    def to_json(self) -> dict[str, object]:
        return {
            "field": self.field, "value": self.value, "origin": self.origin,
            "source": self.source.to_json(), "status": "conflict" if self.conflict else "reported",
        }


def reconcile(claims: list[ModelClaim], warnings: list[Warning], declared: dict | None = None,
              *, subject: str | None = None) -> tuple[ModelClaim, ...]:
    items = [(c.field, c.original or c.value) for c in claims if declared is None or c.origin != "declared"]
    if declared is not None:
        items.extend(declared.items())
    conflicts = conflicting_fields(items)
    for key in sorted(conflicts):
        warnings.append(Warning(
            code="MODEL_METADATA_CONFLICT", severity="warning", object_kind="model", object_id=f"{subject}:{key}" if subject else key,
            message=f"Model sources disagree on {key}. All claims were retained.",
            source=SourceLocation(path="<model>", field=key, collector="metadata"),
            remediation="Compare the source locations in the BOM and correct conflicting inputs.",
        ))
    return tuple(replace(c, conflict=c.field in conflicts and comparison_key(c.field, c.original or c.value) is not None)
                 for c in sorted(claims))
