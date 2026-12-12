"""Validate explicit graph declarations and adapt selection to the bounded collectors."""
from __future__ import annotations

import json
from pathlib import PurePosixPath, PureWindowsPath
from typing import Any

from ai_bom_generator.errors import InvalidInputError

SECTIONS = ("dependencies", "datasets", "prompts", "evals", "training")


def checked(ok, message):
    if not ok:
        raise InvalidInputError(message, "config")


def from_legacy(data: dict) -> dict:
    result = dict(data)
    result["schema_version"] = "2"
    model = result.pop("model", {})
    checked("id" not in model, "Rename legacy model.id before migrating.")
    result["models"] = [{"id": "root", **model}]
    selection = dict(result.pop("artifacts", {}))
    patterns = selection.pop("include", [])
    if patterns:
        result["artifacts"] = [{"id": "weights", "owner": "root", "include": patterns}]
    result["selection"] = selection
    for section in SECTIONS:
        rows = data.get(section, [])
        checked(all(not {"id", "owner"}.intersection(row) for row in rows),
                f"Rename legacy {section} id/owner fields before migrating.")
        if rows:
            result[section] = [{"id": f"{section}-{i}", **row} for i, row in enumerate(rows)]
    return result


def scalar_fields(record: dict) -> dict:
    return {k: v for k, v in record.items() if k not in ("id", "owner") and isinstance(v, (str, int, float))}


def project(data: dict[str, Any]) -> dict:
    try:
        json.dumps(data, allow_nan=False)
    except (ValueError, TypeError, RecursionError) as exc:
        raise InvalidInputError("Use finite JSON-compatible metadata values.", "config") from exc
    if data["schema_version"] == "2.1":
        kinds = {}
        for model in data["models"]:
            for kind, path in model.get("metadata", {}).items():
                checked(path.isprintable() and ":" not in path and "\\" not in path and not PureWindowsPath(path).anchor
                        and ".." not in path.split("/") and PurePosixPath(path).as_posix() == path and path != ".",
                        "Use normalized project-relative metadata paths.")
                checked(kinds.setdefault(path, kind) == kind, "Use one metadata format per file.")
                checked(not data.get("metadata", {}).get(kind), "Choose root or model-specific metadata for each kind.")
                if kind == "shard_index":
                    checked(path.endswith(".safetensors.index.json"), "Expected a .safetensors.index.json path.")
    subjects = {m["id"] for m in data["models"]}
    records = [item for section in ("models", "artifacts", *SECTIONS) for item in data.get(section, [])]
    ids = {row["id"] for row in records}
    checked(len(ids) == len(records), "Graph IDs must be unique across all sections.")
    checked(all(row["owner"] in subjects for row in records if "owner" in row), "Unknown model owner.")
    relations = data.get("relationships", [])
    validate_edges(relations, ids, subjects)

    selection = dict(data.get("selection", {}))
    patterns = [pat for group in data.get("artifacts", []) for pat in group["include"]]
    checked(len(patterns) <= 256, "At most 256 artifact patterns are allowed in total.")
    selection["include"] = list(dict.fromkeys(patterns))
    multi = len(subjects) > 1
    if multi:
        checked(not selection.get("discovery"), "Multi-model projects require explicit artifact owners.")
        switches = data.get("metadata", {})
        checked(not switches.get("config_json") and not switches.get("model_card"),
                "Root config.json and card parsing require a single model.")
    projected = {key: data[key] for key in ("spdx", "output", "warning_policy", "generation", "metadata") if key in data}
    projected["artifacts"] = selection
    projected["model"] = scalar_fields(data["models"][0]) if not multi else {"name": "collection"}
    for section in SECTIONS:
        projected[section] = [dict(scalar_fields(item), id=item["id"]) for item in data.get(section, [])]
    return projected


def validate_edges(relations, ids, subjects):
    edges = {(r["from"], r["type"], r["to"]) for r in relations}
    checked(len(edges) == len(relations), "Duplicate graph relationship.")
    for start, kind, end in edges:
        checked(start in ids and end in ids and start != end, "Invalid relationship endpoint.")
        if kind == "derived-from":
            checked(start in subjects and end in subjects, "Derivation requires two models.")
    pending = {s: set() for s in subjects}
    for start, kind, end in edges:
        if kind == "derived-from":
            pending[start].add(end)
    while pending:
        ready = {s for s, parents in pending.items() if not parents}
        checked(ready, "Cyclic model derivation.")
        pending = {s: parents - ready for s, parents in pending.items() if s not in ready}
