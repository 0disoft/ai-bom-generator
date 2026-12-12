"""Resolve caller-selected local composition inputs without opening any bundle."""
from dataclasses import dataclass
from pathlib import Path, PurePosixPath, PureWindowsPath
import re
import tomllib

from ai_bom_generator.bundle.store import validate
from ai_bom_generator.review.io import ReviewError, require
from ai_bom_generator.security.file_io import open_binary_nofollow, snapshot_stat


@dataclass(frozen=True)
class Source:
    path: Path
    namespace: str
    pin: str | None = None
    replaced: bool = False


def _pairs(values):
    pairs = {}
    for value in values:
        key, _, path = value.partition("=")
        require(re.fullmatch("[a-z][a-z0-9_-]{0,63}", key) and key not in pairs and path,
                "INVALID_SOURCE", "compose")
        pairs[key] = Path(path)
    return pairs


def _read_plan(path):
    limit = 1024 * 1024
    try:
        with open_binary_nofollow(path) as stream:
            before = snapshot_stat(stream.fileno())
            raw = stream.read(limit + 1)
            require(len(raw) <= limit and before == snapshot_stat(stream.fileno()), "INVALID_PLAN", "compose")
        data = tomllib.loads(raw.decode("utf-8"))
    except (OSError, ValueError, RecursionError) as exc:
        raise ReviewError("INVALID_PLAN", "compose") from exc
    validate(data, "compose-plan-v1")
    return data


def _local(root, name):
    require(name.isprintable() and ":" not in name and "\\" not in name and not PureWindowsPath(name).anchor
            and ".." not in name.split("/") and name != "." and PurePosixPath(name).as_posix() == name,
            "INVALID_SOURCE_PATH", "compose")
    path = root / name
    require(path.resolve() == path and not path.is_symlink(), "INVALID_SOURCE_PATH", "compose")
    return path


def resolve(inputs, sources, plan, replacements, links):
    require(sum(map(bool, (inputs, sources, plan))) == 1, "CHOOSE_ONE_INPUT_MODE", "compose")
    require(not replacements or plan, "PLAN_REQUIRED", "compose")
    if plan:
        require(not links, "PLAN_OWNS_LINKS", "compose")
        data = _read_plan(plan)
        overrides = _pairs(replacements)
        root = plan.parent.resolve()
        selected = {}
        for row in data["sources"]:
            key = row["id"]
            require(key not in selected, "DUPLICATE_SOURCE", "compose")
            path = _local(root, row["path"])
            selected[key] = Source(overrides.get(key, path), key, row.get("evidence_id"), key in overrides)
        require(overrides.keys() <= selected.keys(), "UNKNOWN_SOURCE", "compose")
        return sorted(selected.values(), key=lambda s: s.namespace), data.get("links", []), data.get("shared", [])
    bundles = ([Source(path, key) for key, path in sorted(_pairs(sources).items())] if sources else
               [Source(path, f"input{i}") for i, path in enumerate(inputs, 1)])
    relations = []
    for link in links:
        fields = link.split(":")
        require(len(fields) == 3, "INVALID_LINK", "compose")
        relations.append({"from": fields[0], "type": fields[1], "to": fields[2]})
    return bundles, relations, []
