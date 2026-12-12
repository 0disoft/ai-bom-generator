"""Opt-in local evidence. No parsed value can select another input."""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import BinaryIO

import yaml

from ai_bom_generator.collectors.model_headers import (
    MetadataLimit, Reader, bounded, gguf, json_object, require, safetensors, unique_mapping,
)
from ai_bom_generator.collectors.shards import INDEX_BYTES, parse_index, shard_claims
from ai_bom_generator.config import LoadedConfig
from ai_bom_generator.domain.artifact import ModelArtifact, Ownership
from ai_bom_generator.domain.model_claim import COMPARABLE, LIST_FIELDS, ModelClaim, canonical_field, reconcile
from ai_bom_generator.domain.reference import DeclaredReference
from ai_bom_generator.domain.source_location import SourceLocation
from ai_bom_generator.domain.warning import Warning
from ai_bom_generator.security import PathPolicy, Redactor, open_binary_nofollow
from ai_bom_generator.security.file_io import StableFileStat, snapshot_stat

MAX_HEADERS = 64
HEADER_BYTES = 4 * 1024 * 1024
TOTAL_HEADER_BYTES = 32 * 1024 * 1024
CONFIG_BYTES = 1024 * 1024
CARD_BYTES = 64 * 1024
_LOCAL_KEYS = (*COMPARABLE, "license")
_STRICT = Redactor("strict")


class _CardLoader(yaml.BaseLoader):
    depth = 0

    def compose_node(self, parent, index):
        event = self.peek_event()
        require(not isinstance(event, yaml.AliasEvent) and not event.anchor and not event.tag)
        self.depth = bounded(self.depth + 1, 16)
        try:
            return super().compose_node(parent, index)
        finally:
            self.depth -= 1

    def construct_mapping(self, node, deep=False):
        return unique_mapping(self.construct_pairs(node, deep=deep))


def _front_matter(handle: BinaryIO) -> dict:
    data = bytearray()
    remaining = CARD_BYTES
    first = True
    while remaining:
        line = handle.readline(remaining)
        require(bool(line))
        remaining -= len(line)
        if first:
            first = False
            require(line.rstrip(b"\r\n") == b"---")
        elif line.rstrip(b"\r\n") == b"---":
            result = yaml.load(data.decode("utf-8"), Loader=_CardLoader)
            require(isinstance(result, dict))
            return result
        else:
            data.extend(line)
    raise MetadataLimit


def _values(fields: dict, path: str, origin: str, collector: str) -> list[ModelClaim]:
    claims = []
    for raw, value in fields.items():
        key = raw.split(".")[-1]
        field = canonical_field(key)
        original = ()
        if isinstance(value, list):
            require(field in LIST_FIELDS and bool(value))
            bounded(len(value), 16)
            require(all(isinstance(item, str) and item.strip() and "," not in item for item in value))
            original = tuple(_STRICT.redact_text(v) for v in value)
            value = ",".join(sorted(set(value)))
        require(isinstance(value, str) and bool(value.strip()) and value.isprintable())
        bounded(len(value.encode("utf-8")), 512)
        source = SourceLocation(_STRICT.redact_text(path), raw, collector)
        claims.append(ModelClaim(field, _STRICT.redact_text(value.strip()), origin, source, original=original))
    return claims


def _warn(warnings: list[Warning], path: str, limited: bool) -> None:
    path = _STRICT.redact_text(path)
    warnings.append(Warning(
        code="MODEL_METADATA_LIMIT_EXCEEDED" if limited else "MODEL_METADATA_INVALID",
        severity="warning", object_kind="model", object_id=path,
        source=SourceLocation(path, collector="metadata"),
        message=("Model metadata exceeds the inspection budget." if limited else
                 "Model metadata is missing, unsupported, unstable or malformed."),
        remediation="Check the source format and size or disable its metadata switch.",
    ))


# Separate from the existing 32 MiB header budget. Charge each unique source
# before reading it, including malformed files.
TOTAL_SOURCE_BYTES = 32 * 1024 * 1024


def _read_fields(handle: BinaryIO, size: int, kind: str) -> dict:
    if kind == "model_card":
        fields = _front_matter(handle)
    else:
        raw = handle.read(bounded(size, CONFIG_BYTES))
        require(len(raw) == size)
        fields = json_object(raw)
    return {k: fields[k] for k in _LOCAL_KEYS if k in fields}


def _scoped_sources(models, policy, artifacts, ownership, warnings):
    remaining = TOTAL_SOURCE_BYTES
    identities = {a.path: a.identity for a in artifacts}
    local = {m["id"]: [] for m in models}
    consumers = {}
    for model in models:
        for kind, path in model.get("metadata", {}).items():
            consumers.setdefault((path, kind), []).append(model["id"])
    for (path, kind), owners in sorted(consumers.items()):
        try:
            target = policy.root / path
            require(target.resolve(strict=True) == target)
            with open_binary_nofollow(target) as stream:
                before = snapshot_stat(stream.fileno())
                require(path not in identities or identities[path] == before)
                if kind == "shard_index":
                    size = bounded(before.size, INDEX_BYTES)
                    remaining -= bounded(size, remaining)
                    raw = stream.read(size)
                    require(len(raw) == size)
                    index = parse_index(path, raw)
                    require(before == snapshot_stat(stream.fileno()))
                    for key in owners:
                        local[key].extend(shard_claims(policy.root, key, path, index, ownership, warnings))
                else:
                    size = min(before.size, CARD_BYTES) if kind == "model_card" else bounded(before.size, CONFIG_BYTES)
                    remaining -= bounded(size, remaining)
                    fields = _read_fields(stream, before.size, kind)
                    require(before == snapshot_stat(stream.fileno()))
                    parsed = _values(fields, path, "parsed", kind)
                    for key in owners:
                        local[key].extend(parsed)
        except MetadataLimit:
            _warn(warnings, path, True)
        except (OSError, ValueError, yaml.YAMLError, RuntimeError):
            if kind == "shard_index":
                warnings.append(Warning(
                    code="SHARD_INDEX_INVALID", severity="warning", object_kind="artifact",
                    object_id=_STRICT.redact_text(path), source=SourceLocation(_STRICT.redact_text(path), collector=kind),
                    message="Shard index is missing, malformed, unsafe or changed during inspection.",
                    remediation="Use a local Safetensors index with unique keys and relative shard filenames.",
                ))
            else:
                _warn(warnings, path, False)
    return local


def collect_model_claims(
    config: LoadedConfig, policy: PathPolicy, model: list[DeclaredReference],
    artifacts: list[ModelArtifact], check_paths: list[str] | None, warnings: list[Warning],
    ownership: Ownership,
) -> tuple[ModelClaim, ...]:
    switches = config.get_table("metadata")
    models = config.graph["models"] if config.graph and config.graph["schema_version"] == "2.1" else []
    scoped_sources = _scoped_sources(models, policy, artifacts, ownership, warnings) if models else {}
    if not any(switches.values()) and not any(m.get("metadata") for m in models):
        if config.graph:
            for subject in config.graph["models"]:
                reconcile([], warnings, _STRICT.redact_json(subject), subject=subject["id"] if models else None)
        return ()
    declared = dict(model[0].values) if model else {}
    claims = []
    config_path = policy.relative_to_root(config.path) if config.path else "<config>"
    for key in (*_LOCAL_KEYS, "architecture"):
        if key in declared:
            source = SourceLocation(_STRICT.redact_text(config_path), f"model.{key}", "config")
            value = _STRICT.redact_text(declared[key].strip())
            claims.append(ModelClaim(canonical_field(key), value, "declared", source))

    def inspect(path: str, kind: str, identity: StableFileStat | None = None) -> None:
        nonlocal remaining
        try:
            target = policy.root / path
            require(target.resolve(strict=True) == target)
            with open_binary_nofollow(target) as handle:
                before = snapshot_stat(handle.fileno())
                require(identity is None or identity == before)
                if kind in ("model_card", "config_json"):
                    fields = _read_fields(handle, before.size, kind)
                else:
                    limit = min(HEADER_BYTES, remaining)
                    reader = Reader(handle, limit)
                    try:
                        fields = (gguf if kind == "gguf" else safetensors)(reader, before.size)
                    finally:
                        remaining -= limit - reader.remaining
                require(before == snapshot_stat(handle.fileno()))
            if kind in ("model_card", "config_json"):
                claims.extend(_values(fields, path, "parsed", kind))
            else:
                claims.extend(_values(fields, path, "observed", kind))
        except MetadataLimit:
            _warn(warnings, path, True)
        except (OSError, ValueError, yaml.YAMLError, RuntimeError):
            _warn(warnings, path, False)

    remaining = TOTAL_HEADER_BYTES
    if switches.get("config_json"):
        inspect("config.json", "config_json")
    if switches.get("model_card"):
        if card := declared.get("model_card"):
            inspect(card, "model_card")
        elif not any(w.code == "SKIPPED_SYMLINK" and w.object_kind == "model" for w in warnings):
            _warn(warnings, "MODEL_CARD.md", False)
    if switches.get("artifact_headers"):
        candidates = ([(path, None) for path in check_paths] if check_paths is not None else
                      [(a.path, a.identity) for a in artifacts if a.path.lower().endswith((".safetensors", ".gguf"))])
        for index, (path, identity) in enumerate(sorted(candidates)):
            if index >= MAX_HEADERS or remaining == 0:
                _warn(warnings, path, True)
                break
            inspect(path, Path(path).suffix.lower()[1:], identity)
    if config.graph and len(config.graph["models"]) > 1:
        scoped = []
        for subject in config.graph["models"]:
            key = subject["id"]
            local = [c for c in claims if any(owner == key for owner, _ in ownership.get(c.source.path, ()))]
            local.extend(scoped_sources.get(key, ()))
            for field in (*_LOCAL_KEYS, "architecture"):
                value = subject.get(field)
                if isinstance(value, str):
                    local.append(ModelClaim(canonical_field(field), _STRICT.redact_text(value.strip()),
                                            "declared", SourceLocation(config_path, f"{key}.{field}", "config")))
            reconciled = reconcile(local, warnings, _STRICT.redact_json(subject), subject=key if models else None)
            scoped.extend(replace(c, subject=key) for c in reconciled)
        return tuple(scoped)
    if models:
        claims.extend(scoped_sources[models[0]["id"]])
    typed = _STRICT.redact_json(config.graph["models"][0]) if config.graph else None
    return reconcile(claims, warnings, typed, subject=models[0]["id"] if models else None)
