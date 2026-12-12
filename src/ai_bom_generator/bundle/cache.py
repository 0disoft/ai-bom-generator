"""Local projection cache. Collection and byte verification always run first."""
from dataclasses import fields
from hashlib import sha256
import json
import os
from pathlib import Path

from ai_bom_generator import __version__
from ai_bom_generator.bundle.graph import digest
from ai_bom_generator.domain.artifact import ModelArtifact
from ai_bom_generator.errors import InvalidInputError
from ai_bom_generator.exporters.spdx_json import SUPPORTED_FORMAT as SPDX_JSON
from ai_bom_generator.reporting.json_writer import write_json_file
from ai_bom_generator.review.io import ReviewError, read_json


# Increment the affected revision when its projection or metadata mapping changes.
REVISIONS = {"cyclonedx-json-1.7": 1, "spdx-ai": 1, SPDX_JSON: 1}


def _component(value):
    # Stable file identity is private to collection. Keep the measured digest.
    if isinstance(value, ModelArtifact):
        value = {k: v for k, v in vars(value).items() if k != "identity"}
    raw = json.dumps(value, default=vars, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    return sha256(raw.encode("utf-8")).digest()


def _checksum(key, payload):
    # Large component lists dominate projections. Encode bounded slices in
    # the native encoder and combine their fixed-width hashes in order.
    checksum = sha256(key.encode("ascii"))
    for field, value in sorted(payload.items()):
        if isinstance(value, list):
            checksum.update(_component((field, "array", len(value))))
            for offset in range(0, len(value), 128):
                checksum.update(_component(value[offset:offset + 128]))
        else:
            checksum.update(_component((field, "value", value)))
    return checksum.hexdigest()


class ProjectionCache:
    def __init__(self, directory: Path, project: Path, bundle: Path, refresh: bool):
        root = directory.resolve()
        if directory.is_symlink() or any(root.is_relative_to(p) or p.is_relative_to(root)
                                         for p in (project.resolve(), bundle.resolve())):
            raise InvalidInputError("Use a separate, private cache directory outside project and bundle.")
        try:
            root.mkdir(mode=0o700, parents=True, exist_ok=True)
            stat = root.stat()
        except OSError as exc:
            raise InvalidInputError("Cannot open projection cache directory.") from exc
        if os.name == "posix" and (stat.st_uid != os.getuid() or stat.st_mode & 0o022):
            raise InvalidInputError("Use an owned cache directory without group or public write access.")
        self.root = root
        self.project = digest(str(project.resolve()))
        self.refresh = refresh
        self.hits = self.misses = self.write_errors = 0
        self._components = {}

    def _fingerprint(self, view):
        # The cache lives for one generation. Hold immutable components by
        # identity so a shared package is encoded once, even across subjects.
        sections = {}
        for field in fields(view):
            if field.name == "target_root":
                continue
            value = getattr(view, field.name)
            if not isinstance(value, tuple):
                sections[field.name] = _component(value).hex()
                continue
            group = sha256()
            for item in value:
                key = id(item)
                if key not in self._components:
                    self._components[key] = (item, _component(item))
                group.update(self._components[key][1])
            sections[field.name] = group.hexdigest()
        return digest(sections)

    def project_subject(self, subject, view, run, created, redactor):
        if redactor.mode != "strict":
            raise InvalidInputError("Projection caching requires strict redaction.")
        fingerprint = self._fingerprint(view)
        for name, export in run.exporters.items():
            slot = digest([self.project, subject, name])
            path = self.root / f"projection-v1-{slot}.json"
            metadata = [run.config.get_table("spdx"), created] if name == SPDX_JSON else None
            key = digest(["component-v1", __version__, name, REVISIONS[name], slot, fingerprint, metadata])
            payload = None if self.refresh else self._read(path, key)
            if payload is None:
                self.misses += 1
                payload = export(view, redactor)
                try:
                    if path.is_symlink():
                        raise OSError("Invalid cache destination")
                    write_json_file(path, {"key": key, "payload": payload, "checksum": _checksum(key, payload)},
                                    compact=True)
                except OSError:
                    self.write_errors += 1
            else:
                self.hits += 1
            yield (subject, name), payload

    @staticmethod
    def _read(path, key):
        try:
            entry = read_json(path, "cache")
            payload = entry.get("payload")
            if (entry.get("key") == key and isinstance(payload, dict)
                    and entry.get("checksum") == _checksum(key, payload)):
                return payload
        except (ReviewError, ValueError, RecursionError):
            return None
