"""Offline, non-overwriting import. Never infer missing graph edges from exports."""
import json
from pathlib import Path
import tomllib

from ai_bom_generator.bundle.graph import digest, finish
from ai_bom_generator.bundle.store import load, publish
from ai_bom_generator.config.graph import SECTIONS, from_legacy, project
from ai_bom_generator.config.loader import load_config, MAX_CONFIG_BYTES, _validate_config_schema
from ai_bom_generator.errors import InvalidInputError
from ai_bom_generator.review.bom import parse_bom
from ai_bom_generator.review.io import read_json, manifest_entries, require
from ai_bom_generator.review.verify import verify
from ai_bom_generator.security import PathPolicy


def literal(value):
    if isinstance(value, dict):
        return "{ " + ", ".join(f"{literal(k)} = {literal(v)}" for k, v in value.items()) + " }"
    if isinstance(value, list):
        return "[" + ", ".join(map(literal, value)) + "]"
    return json.dumps(value, ensure_ascii=False, allow_nan=False).replace("\x7f", "\\u007F")


def convert(data):
    converted = from_legacy(data)
    _validate_config_schema(converted)
    project(converted)
    try:
        text = "".join(f"{k} = {literal(v)}\n" for k, v in converted.items())
    except (ValueError, TypeError, RecursionError) as exc:
        raise InvalidInputError("Cannot represent non-JSON values. Review source types.", "config") from exc
    require(len(text.encode()) <= MAX_CONFIG_BYTES and tomllib.loads(text) == converted, "INVALID_CONVERSION")
    return text


def migrate_config(path: Path, output: Path):
    config = load_config(path, PathPolicy(path.resolve().parent))
    if config.graph:
        raise InvalidInputError("Expected a version 1 config.", "config")
    text = convert(config.data)
    try:
        with output.open("x", encoding="utf-8") as handle:
            handle.write(text)
    except OSError as exc:
        raise InvalidInputError("Cannot create new config. Choose an unused path.", "output") from exc
    converted = tomllib.loads(text)
    return {"status": "converted", "model": "root", "unassigned": [
        row["id"] for section in SECTIONS
        for row in converted.get(section, [])]}


def migrate_bundle(path: Path, output: Path, output_root=None):
    require(not output.exists() and not output.is_symlink(), "DESTINATION_EXISTS")
    original = read_json(path, "manifest")
    entries = manifest_entries(original)
    verify(path, output_root, None)
    require(original == read_json(path, "manifest"), "FILE_CHANGED")
    exports, observations = {}, []
    warnings = None
    for role, entry in entries.items():
        payload = read_json(path.resolve().parent / entry["path"], role, entry)
        if role == "warning_report":
            warnings = dict(payload, schema_version="2")
        elif role.startswith("bom"):
            bom = parse_bom(payload)
            if not exports:
                for name, (size, sha) in bom.artifacts.items():
                    observations.append(dict(kind="artifact", owner="root", logical_id="root", path=name,
                                             content_id="sha256:" + sha, occurrence_id=digest(["root", "root", name]),
                                             size=size, digest=sha, digest_algorithm="sha256",
                                             selected_by=bom.records["artifact", name][0]["selected_by"],
                                             source={"path": "<legacy>"}))
            exports["root", bom.format] = payload
    documents = {fmt: digest(doc) for (_, fmt), doc in exports.items()}
    graph = {"schema_version": "1", "source": "imported", "components": [], "relationships": [],
             "subjects": [dict(id="root", kind="models", revision_id=digest(documents))]}
    observations.append({"kind": "legacy", "documents": documents})
    parts = finish(graph, [], observations)
    return publish(output, parts, exports, warnings, dict(decision="not-assessed", matched=[]),
                   legacy_generation_id=original["generation_id"])


def migrate(args):
    if args.kind == "config":
        return migrate_config(args.source, args.output)
    if args.kind == "bundle":
        return migrate_bundle(args.source, args.output, args.output_root)
    parts, report = load(args.source)
    return {"summary": report["summary"], "subjects": parts["graph"]["subjects"],
            "source": parts["graph"]["source"], "relationships": parts["graph"]["relationships"]}
