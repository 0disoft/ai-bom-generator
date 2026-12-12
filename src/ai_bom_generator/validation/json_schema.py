from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
import json
from pathlib import Path
from typing import Any

from jsonschema import Draft7Validator, validators
from referencing import Registry
from referencing.exceptions import Unresolvable


@dataclass
class SchemaValidationError(Exception):
    schema_name: str
    message: str
    path: tuple[str, ...]

    def __str__(self) -> str:
        location = ".".join(self.path) if self.path else "<root>"
        return f"{self.schema_name} validation failed at {location}: {self.message}"


def load_schema(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def validate_with_schema(payload: Any, schema_path: Path, schema_name: str) -> None:
    schema = load_schema(schema_path)
    validator_class = validators.validator_for(schema)
    validator_class.check_schema(schema)
    validator = validator_class(schema)
    errors = sorted(validator.iter_errors(payload), key=lambda item: list(item.path))
    if errors:
        first = errors[0]
        raise SchemaValidationError(schema_name=schema_name, message=first.message, path=tuple(str(item) for item in first.path))


def _unique_items(validator, enabled, instance, schema):
    # Distinct string references prove JSON object inequality. Otherwise use
    # Draft 7 equality, including its handling of numbers and booleans.
    if enabled and isinstance(instance, list) and len(instance) > 1:
        seen = set()
        for item in instance:
            ref = item.get("bom-ref") if isinstance(item, dict) else None
            if not isinstance(ref, str) or ref in seen:
                break
            seen.add(ref)
        else:
            return
    yield from Draft7Validator.VALIDATORS["uniqueItems"](validator, enabled, instance, schema)


_ReferencedDraft7 = validators.extend(Draft7Validator, {"uniqueItems": _unique_items})


@lru_cache(maxsize=4)
def _checked_draft7_schema(text: str) -> dict[str, Any]:
    # Cache only checked schema content. Each document gets its own validator.
    schema = json.loads(text)
    Draft7Validator.check_schema(schema)
    return schema


def validate_with_draft7(payload: Any, schema_path: Path, schema_name: str) -> None:
    schema = _checked_draft7_schema(schema_path.read_text(encoding="utf-8"))
    try:
        errors = sorted(_ReferencedDraft7(schema, registry=Registry()).iter_errors(payload), key=lambda item: list(item.path))
    except Unresolvable as exc:
        raise SchemaValidationError(schema_name, "Unsupported external schema reference", ()) from exc
    if errors:
        first = errors[0]
        raise SchemaValidationError(schema_name=schema_name, message=first.message, path=tuple(str(item) for item in first.path))
