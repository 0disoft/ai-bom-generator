# llmnav/1 module
# id=aibom.bundle.store
# role=Publish and verify portable evidence bundles with scoped exports, relative paths and a committed manifest.
# owns=bundle contracts|evidence identity checks|portable publication and verification
# excludes=model collection|command option precedence
# search=verify portable bundle|bundle evidence ID|bundle manifest v3
# invariant=Every exported subject must agree with the canonical artifact observations before publication and review.
# stability=contract
# /llmnav
"""Publish a self-contained set, and validate the same contracts on import."""
from pathlib import Path
import uuid

from ai_bom_generator import __version__
from ai_bom_generator.bundle.graph import coverage, digest, value_kind
from ai_bom_generator.bundle.projection import bind, check_binding
from ai_bom_generator.config.graph import validate_edges
from ai_bom_generator.errors import InvalidInputError
from ai_bom_generator.exporters.registry import EXPORTERS
from ai_bom_generator.reporting.json_writer import json_size, write_json_output_set
from ai_bom_generator.review.bom import parse_bom
from ai_bom_generator.review.io import MAX_REPORT, ReviewError, read_json, read_manifest_with_digest, require
from ai_bom_generator.review.verify import _inside, _verify_artifacts
from ai_bom_generator.validation import SchemaValidationError, validate_with_schema

FILES = {"identities": ("reports/identities.json", "identities-v1"),
         "graph": ("evidence/graph.json", "evidence-graph-v1"),
         "claims": ("evidence/claims.json", "claims-v1"),
         "observations": ("evidence/observations.json", "observations-v1"),
         "summary": ("reports/summary.json", "summary-v3"),
         "warning_report": ("reports/warnings.json", "warning-report-v2")}


def validate(payload, contract):
    try:
        validate_with_schema(payload, Path(__file__).parent / "schema" / f"aibom-{contract}.schema.json", contract)
    except SchemaValidationError as exc:
        raise ReviewError("INVALID_SCHEMA", contract) from exc


def decision(warnings, fail_all, codes):
    matched = sorted({item.code for item in warnings if fail_all or item.code in codes})
    return {"decision": "blocked" if matched else "allowed", "matched": matched}


def export_path(subject, fmt):
    require(fmt in EXPORTERS, "UNSUPPORTED_FORMAT")
    return f"exports/{subject}/{EXPORTERS[fmt].filename}"


def inspect_parts(parts, exports, mappings, identity, *, parsed=None):
    graph = parts["graph"]
    subjects = {item["id"] for item in graph["subjects"]}
    ids = subjects | {item["id"] for item in graph["components"]}
    require(len(ids) == len(graph["components"]) + len(graph["subjects"]), "DUPLICATE_ID")
    try:
        validate_edges(graph["relationships"], ids, subjects)
    except InvalidInputError as exc:
        raise ReviewError("INVALID_RELATION", "graph") from exc
    owned = {(edge["from"], edge["to"]) for edge in graph["relationships"] if edge["type"] == "contains"}
    groups = {node["id"] for node in graph["components"] if node["kind"] == "artifacts"}
    for row in parts["claims"]["claims"]:
        require(row["subject"] in ids and row["value_type"] == value_kind(row["value"]) and row["evidence_id"] == digest(
            {k: v for k, v in row.items() if k != "evidence_id"}), "INVALID_CLAIM")
    artifacts = {}
    scoped = {key: {} for key in subjects}
    dependencies = {node["id"] for node in graph["components"] if node["kind"] == "dependencies"}
    for item in parts["observations"]["observations"]:
        if item["kind"] == "dependency":
            require(set(item["references"]) <= dependencies, "INVALID_DEPENDENCY")
            info = {k: v for k, v in item.items() if k not in
                    {"kind", "references", "logical_id", "revision_id", "occurrence_id", "source"}}
            require(item["revision_id"] == digest(info) and item["occurrence_id"] ==
                    digest([item["logical_id"], item["source"], item["revision_id"]]), "INVALID_OCCURRENCE")
        if item["kind"] != "artifact":
            continue
        owner, path = item["owner"], item["path"]
        logical = item["logical_id"]
        require(owner in subjects and (owner == logical or (logical in groups and (owner, logical) in owned)),
                "INVALID_OWNER")
        require(item["occurrence_id"] == digest([owner, logical, path]), "INVALID_OCCURRENCE")
        value = (item["size"], item["digest"])
        require(item["content_id"] == "sha256:" + item["digest"] and
                artifacts.setdefault(path, value) == value, "ARTIFACT_MISMATCH")
        scoped[owner][path] = value
    require({key for key, fmt in exports} == subjects, "INVALID_SUBJECTS")
    require(set(mappings) == {export_path(*k) for k in exports}, "IDENTITY_MISMATCH")
    for (key, fmt), payload in exports.items():
        bom = parse_bom(payload)
        if parsed is not None:
            parsed[key, fmt] = bom
        if graph["source"] == "collected":
            check_binding(payload, key, identity, mappings[export_path(key, fmt)])
        require(bom.format == fmt, "FORMAT_MISMATCH")
        require(bom.artifacts == scoped[key], "ARTIFACT_MISMATCH", "bom")
    return artifacts


def publish(root, parts, exports, warnings, policy, *, legacy_generation_id=None,
            composition=None, dry_run=False):
    root = root.resolve() if root is not None else Path(".")
    for key, payload in parts.items():
        validate(payload, FILES[key][1])
    identity = digest(parts)
    imported = parts["graph"]["source"] == "imported"
    mappings = {export_path(*key): ({} if imported else bind(payload, key[0], identity))
                for key, payload in exports.items()}
    artifacts = inspect_parts(parts, exports, mappings, identity)
    identities = {"schema_version": "1", "mappings": mappings}
    validate(identities, "identities-v1")
    listed = [dict(subject=key, format=fmt, path=export_path(key, fmt)) for key, fmt in sorted(exports)]
    for row in warnings["warnings"]:
        row["warning_id"] = digest(row)
    matched_ids = sorted(row["warning_id"] for row in warnings["warnings"] if row["code"] in policy["matched"])
    code = 10 if policy["decision"] == "blocked" else 0
    limitations = ["Exports are projections. Consult the graph for typed claims and relationships."]
    if len(parts["graph"]["subjects"]) > 1:
        limitations.append("Unassigned references remain in the graph and are excluded from subject projections.")
    if imported:
        limitations.append("Legacy identities and original types are unresolved. Recollect before comparison.")
    summary = dict(schema_version="3", tool=f"ai-bom-generator {__version__}",
                   generation="imported" if imported else "success", evidence_id=identity,
                   policy=policy, matched_warning_ids=matched_ids, coverage=coverage(parts), warning_count=len(warnings["warnings"]),
                   artifact_count=len(artifacts), exit_code=code, exports=listed,
                   limitations=limitations)
    if imported:
        summary["legacy_generation_id"] = legacy_generation_id
    validate(summary, "summary-v3")
    validate(warnings, "warning-report-v2")
    items = [(role, root / FILES[role][0], payload)
             for role, payload in dict(parts, summary=summary, warning_report=warnings, identities=identities).items()]
    if composition is not None:
        composition = dict(composition, summary=summary, evidence_id=identity, exit_code=code)
        validate(composition, "composition-v1")
        items.append(("composition", root / "reports/composition.json", composition))
    meta = {}
    for entry in listed:
        path = root / entry["path"]
        meta[path] = entry
        items.append(("bom", path, exports[entry["subject"], entry["format"]]))
    if dry_run:
        # Measure the same UTF-8 representation as the publisher without staging any files.
        for role, _, payload in items:
            require(json_size(payload) <= MAX_REPORT, "SIZE_LIMIT", role)
        return composition
    for _, path, _ in items + [("manifest", root / "manifest.json", {})]:
        if path.resolve() != path or path.is_symlink() or (path.exists() and not path.is_file()):
            raise InvalidInputError("Bundle destination must contain only regular output paths.", "output")

    def manifest(records):
        files = []
        for role, path, sha, size in records:
            require(size <= MAX_REPORT, "SIZE_LIMIT", role)
            if role == "composition":
                continue  # Staged atomically, deliberately outside the portable v3 manifest.
            entry = dict(role=role, path=path.relative_to(root).as_posix(), sha256=sha, size_bytes=size)
            entry.update(meta.get(path, {}))
            files.append(entry)
        payload = dict(schema_version="ai-bom-output-manifest/v3", status="committed",
                       generation_id=uuid.uuid4().hex, evidence_id=identity, files=files)
        validate(payload, "output-manifest-v3")
        return payload

    write_json_output_set(items, root / "manifest.json", manifest_builder=manifest)
    return summary


def load(root, model_directory=None):
    documents, report, *_ = verified_contents(root, model_directory)
    return documents, report


def verified_contents(root, model_directory=None, *, parsed=None, include_digest=False):
    """Return the exact payloads verified in this read, including export crosswalks."""
    require(root.is_dir() and not root.is_symlink(), "INVALID_DIRECTORY", "manifest")
    root = root.resolve()
    manifest_digest = None
    if include_digest:
        manifest, manifest_digest = read_manifest_with_digest(root / "manifest.json")
    else:
        manifest = read_json(root / "manifest.json", "manifest")
    validate(manifest, "output-manifest-v3")
    documents, exports, listed = {}, {}, []
    for entry in manifest["files"]:
        role = entry["role"]
        if role == "bom":
            key = (entry["subject"], entry["format"])
            require(key not in exports, "DUPLICATE_PATH", role)
            relative = export_path(*key)
            listed.append(dict(subject=key[0], format=key[1], path=relative))
        else:
            require(role not in documents, "INVALID_ROLES", role)
            relative = FILES[role][0]
        require(relative == entry["path"], "UNSAFE_PATH", role)
        payload = read_json(_inside(root, root / relative, role), role, entry)
        if role == "bom":
            exports[key] = payload
        else:
            validate(payload, FILES[role][1])
            documents[role] = payload
    require(documents.keys() == FILES.keys(), "INVALID_ROLES")
    identities = documents.pop("identities")
    summary = documents.pop("summary")
    warnings = documents.pop("warning_report")
    require(summary["evidence_id"] == manifest["evidence_id"] == digest(documents), "EVIDENCE_MISMATCH")
    artifacts = inspect_parts(documents, exports, identities["mappings"], manifest["evidence_id"], parsed=parsed)
    imported = documents["graph"]["source"] == "imported"
    decision_name = summary["policy"]["decision"]
    matched = summary["policy"]["matched"]
    for row in warnings["warnings"]:
        require(row["warning_id"] == digest({k: v for k, v in row.items() if k != "warning_id"}),
                "REPORT_MISMATCH", "warning_report")
    require(summary["matched_warning_ids"] == sorted(row["warning_id"] for row in warnings["warnings"]
                                                     if row["code"] in matched), "REPORT_MISMATCH", "summary")
    require(summary["generation"] == ("imported" if imported else "success")
            and decision_name == ("not-assessed" if imported else "blocked" if matched else "allowed")
            and set(matched) <= {item["code"] for item in warnings["warnings"]}, "REPORT_MISMATCH", "summary")
    require(summary["exports"] == sorted(listed, key=lambda e: (e["subject"], e["format"]))
            and summary["coverage"] == coverage(documents)
            and summary["artifact_count"] == len(artifacts)
            and summary["warning_count"] == warnings["warning_count"] == len(warnings["warnings"])
            and summary["exit_code"] == (10 if summary["policy"]["decision"] == "blocked" else 0),
            "REPORT_MISMATCH", "summary")
    if model_directory is not None:
        _verify_artifacts(model_directory, artifacts)
    report = dict(status="verified", files=len(manifest["files"]), formats=sorted({k[1] for k in exports}),
                  artifacts_checked=len(artifacts) if model_directory else 0, evidence_id=manifest["evidence_id"],
                  summary=summary)
    if include_digest:
        report["manifest_sha256"] = manifest_digest
    return documents, report, exports, identities["mappings"], warnings["warnings"]
