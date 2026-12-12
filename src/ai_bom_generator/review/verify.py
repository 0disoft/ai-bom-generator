"""Verify an output set within an explicitly bounded local directory."""
from pathlib import Path

from ai_bom_generator.errors import CollectorError
from ai_bom_generator.hashing import sha256_file_snapshot
from ai_bom_generator.review.bom import parse_bom
from ai_bom_generator.review.io import ReviewError, manifest_entries, read_json, require
from ai_bom_generator.validation import SchemaValidationError, validate_with_schema


def _schema(data, name, role):
    path = Path(__file__).parent / "schema" / f"aibom-{name}.schema.json"
    try:
        validate_with_schema(data, path, name)
    except SchemaValidationError as exc:
        raise ReviewError("INVALID_SCHEMA", role) from exc


def _inside(root, path, role):
    require(".." not in path.parts and path.is_relative_to(root) and path.resolve() == path, "UNSAFE_PATH", role)
    return path


def _verify_artifacts(directory, artifacts):
    root = directory.resolve()
    require(root.is_dir(), "INVALID_DIRECTORY", "artifact")
    require(sum(size for size, _ in artifacts.values()) <= 25 * 1024**3, "SIZE_LIMIT", "artifact")
    for name, (size, digest) in sorted(artifacts.items()):
        path = _inside(root, root / name, "artifact")
        require(path.is_file(), "MISSING_FILE", "artifact")
        require(size <= 16 * 1024**3 and path.stat().st_size == size, "SIZE_MISMATCH", "artifact")
        try:
            snapshot = sha256_file_snapshot(path)
        except CollectorError as exc:
            raise ReviewError("UNREADABLE_FILE", "artifact") from exc
        require(snapshot.size == size and snapshot.digest == digest, "HASH_MISMATCH", "artifact")


def verify(manifest: Path, output_root: Path | None, model_directory: Path | None) -> dict:
    data = read_json(manifest, "manifest")
    if data.get("schema_version") == "ai-bom-output-manifest/v3":
        from ai_bom_generator.bundle.store import load
        require(manifest.name == "manifest.json" and output_root is None, "BUNDLE_ROOT_FIXED", "manifest")
        return load(manifest.parent, model_directory)[1]
    return _verify_legacy(data, manifest, output_root, model_directory)


def _verify_legacy(data, manifest, output_root, model_directory):
    """Adapt v1/v2 output sets without applying portable bundle conventions."""
    entries = manifest_entries(data)
    version = data["schema_version"][-1]
    _schema(data, f"output-manifest-v{version}", "manifest")
    root = (output_root or manifest.parent).resolve()
    require(root.is_dir(), "INVALID_DIRECTORY", "manifest")
    used = {manifest.resolve()}
    paths = {}
    for role, entry in entries.items():
        candidate = Path(entry["path"])
        path = _inside(root, candidate if candidate.is_absolute() else manifest.resolve().parent / candidate, role)
        require(path not in used, "DUPLICATE_PATH", role)
        used.add(path)
        paths[role] = path

    formats = {}
    artifacts = None
    summary = None
    for role, path in paths.items():
        payload = read_json(path, role, entries[role])
        if role == "warning_report":
            _schema(payload, "warning-report-v1", role)
            warnings = payload["warnings"]
            require(len(warnings) == payload["warning_count"], "REPORT_MISMATCH", role)
        elif role == "summary":
            _schema(payload, f"summary-v{version}", role)
            summary = payload
        else:
            bom = parse_bom(payload)
            require(role == "bom" or role == f"bom:{bom.format}", "FORMAT_MISMATCH", role)
            require(artifacts is None or artifacts == bom.artifacts, "ARTIFACT_MISMATCH", role)
            artifacts = bom.artifacts
            formats[bom.format] = entries[role]["path"]
    if artifacts is None:
        raise ReviewError("INVALID_ROLES", "manifest")
    if summary is not None:
        expected = summary["bom_paths"] if version == "2" else {summary["format"]: summary["bom_path"]}
        status = "failed" if summary["exit_code"] == 10 else "success-with-warnings" if warnings else "success"
        require(summary["exit_code"] in (0, 10) and summary["status"] == status, "REPORT_MISMATCH", "summary")
        require(expected == formats and summary["warning_report_path"] == entries["warning_report"]["path"]
                and summary["artifact_count"] == len(artifacts) and summary["warnings"] == warnings
                and summary["warning_count"] == len(warnings), "REPORT_MISMATCH", "summary")
    if model_directory is not None:
        _verify_artifacts(model_directory, artifacts)
    return {"status": "verified", "files": len(entries), "formats": sorted(formats),
            "artifacts_checked": len(artifacts) if model_directory is not None else 0}
