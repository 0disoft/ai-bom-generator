"""Validate a local Safetensors index without following it to read weights."""
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path, PurePosixPath, PureWindowsPath

from ai_bom_generator.collectors.model_headers import bounded, json_object, require
from ai_bom_generator.domain.artifact import Ownership
from ai_bom_generator.domain.model_claim import ModelClaim
from ai_bom_generator.domain.source_location import SourceLocation
from ai_bom_generator.domain.warning import Warning
from ai_bom_generator.security import Redactor

INDEX_BYTES = 4 * 1024 * 1024
MAX_SHARDS = 4096
_STRICT = Redactor("strict")


@dataclass(frozen=True)
class ShardIndex:
    digest: str
    paths: tuple[str, ...]


def parse_index(path: str, raw: bytes) -> ShardIndex:
    weights = json_object(raw).get("weight_map")
    if not isinstance(weights, dict) or not weights:
        raise ValueError("Expected a non-empty weight map.")
    parent = PurePosixPath(path).parent
    names = set()
    for tensor, name in weights.items():
        require(bool(tensor) and isinstance(name, str) and name.endswith(".safetensors"))
        require(len(name) <= 1024 and name.isprintable() and "\\" not in name and ":" not in name
                and not PureWindowsPath(name).anchor and ".." not in name.split("/")
                and PurePosixPath(name).as_posix() == name)
        names.add((parent / name).as_posix())
        bounded(len(names), MAX_SHARDS)
    return ShardIndex(sha256(raw).hexdigest(), tuple(sorted(names)))


def shard_claims(root: Path, subject: str, path: str, index: ShardIndex, ownership: Ownership,
                 warnings: list[Warning]) -> list[ModelClaim]:
    source = SourceLocation(_STRICT.redact_text(path), "weight_map", "shard_index")
    issues = {"SHARD_MISSING": [], "SHARD_UNSELECTED": [], "SHARD_DUPLICATE": []}
    for relative in index.paths:
        target = root / relative
        try:
            present = target.resolve(strict=True) == target and target.is_file()
        except (OSError, RuntimeError):
            present = False
        count = sum(owner == subject for owner, _ in ownership.get(relative, ()))
        if not present:
            issues["SHARD_MISSING"].append(relative)
        elif not count:
            issues["SHARD_UNSELECTED"].append(relative)
        elif count > 1:
            issues["SHARD_DUPLICATE"].append(relative)
    reasons = {"SHARD_MISSING": "missing or inaccessible", "SHARD_UNSELECTED": "outside this model's selection",
               "SHARD_DUPLICATE": "selected by several groups of this model"}
    values = {"shard_index_sha256": index.digest, "shard_count": str(len(index.paths))}
    for code, names in issues.items():
        values[code.lower() + "_count"] = str(len(names))
        if names:
            first = _STRICT.redact_text(names[0])
            warnings.append(Warning(
                code=code, severity="warning", object_kind="model", object_id=subject, source=source,
                message=f"{len(names)} indexed shard(s) {reasons[code]}. First affected path: {first}",
                remediation="Check the index and this model's artifact groups and exclusions.",
            ))
    values["shard_status"] = "incomplete" if any(issues.values()) else "complete"
    return [ModelClaim(field, value, "observed" if field == "shard_index_sha256" else "parsed", source)
            for field, value in values.items()]
