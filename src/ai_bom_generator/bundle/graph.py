"""Canonical evidence identities. Paths identify occurrences, never file contents."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import asdict, replace
from hashlib import sha256
from pathlib import Path
import json

from ai_bom_generator.config.graph import SECTIONS, from_legacy, scalar_fields
from ai_bom_generator.domain.model_claim import canonical_field, conflicting_fields
from ai_bom_generator.domain.reference import DeclaredReference
from ai_bom_generator.domain.source_location import SourceLocation
from ai_bom_generator.errors import InvalidInputError


def digest(value) -> str:
    raw = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    return sha256(raw.encode("utf-8")).hexdigest()


def canonical(rows):
    return sorted(rows, key=digest)


def value_kind(value):
    return {int: "integer", float: "number", bool: "boolean", str: "string",
            list: "array", dict: "object"}.get(type(value))


def claim(subject, field, value, source, origin="declared", status="reported"):
    if status == "reported" and (value in ("", "NOASSERTION") or value == [] or value == {}):
        status = "unknown"
    if "REDACTED" in json.dumps(value):
        status = "redacted"
    row = dict(subject=subject, field=field, value=value, value_type=value_kind(value),
               origin=origin, source=source, status=status)
    return row


def finish(graph, claims, observations):
    by_field = defaultdict(list)
    for row in claims:
        by_field[row["subject"], row["field"]].append(row)
    for (_, field), records in by_field.items():
        reported = [row for row in records if row["status"] in ("reported", "conflict")]
        if conflicting_fields((field, row["value"]) for row in reported):
            for row in reported:
                row["status"] = "conflict"
    if profile := graph.get("coverage"):
        for subject in graph["subjects"]:
            for field in profile["fields"]:
                if (subject["id"], field) not in by_field:
                    claims.append(claim(subject["id"], field, "", {"path": "<coverage>", "field": field},
                                        "assessed", "unavailable"))
    for row in claims:
        row["evidence_id"] = digest(row)
    for key in ("subjects", "components", "relationships"):
        graph[key] = canonical(graph[key])
    return {"graph": graph, "claims": {"schema_version": "1", "claims": canonical(claims)},
            "observations": {"schema_version": "1", "observations": canonical(observations)}}


def coverage_state(states: set[str]) -> str:
    return "conflicted" if "conflict" in states else "satisfied" if "reported" in states else "unknown"


def coverage(parts):
    graph = parts["graph"]
    profile = graph.get("coverage")
    if not profile:
        return {"status": "not-assessed"}
    index = defaultdict(set)
    for row in parts["claims"]["claims"]:
        index[row["subject"], row["field"]].add(row["status"])
    counts = dict(satisfied=0, unknown=0, conflicted=0)
    for subject in graph["subjects"]:
        for field in profile["fields"]:
            states = index[subject["id"], field]
            counts[coverage_state(states)] += 1
    return dict(status="assessed", profile=profile["profile"], required=sum(counts.values()), **counts)


def artifact_record(artifact, owner, group, redactor):
    data = redactor.redact_json(artifact.to_json())
    data["source"] = {"path": "<config>", "field": group}
    path = data["path"]
    if path != artifact.path:
        raise InvalidInputError("Cannot publish a masked artifact path as a verifiable identity.", "artifact")
    return dict(kind="artifact", owner=owner, logical_id=group, occurrence_id=digest([owner, group, path]),
                content_id="sha256:" + artifact.digest, **data)


def _declarations(data, config_name, redactor):
    graph = {"schema_version": "1", "subjects": [], "components": [],
             "relationships": list(data.get("relationships", [])), "source": "collected"}
    if "coverage" in data:
        graph["coverage"] = data["coverage"]
    claims = []
    for section in ("models", *SECTIONS):
        for record in data.get(section, []):
            key = record["id"]
            fields = redactor.redact_json({k: v for k, v in record.items() if k not in ("id", "owner")})
            if data["schema_version"] == "2.1" and section == "models":
                fields.pop("metadata", None)  # Input controls are not declarations.
            node = {"id": key, "kind": section, "revision_id": digest(fields)}
            if section == "models":
                graph["subjects"].append(node)
            else:
                graph["components"].append(node)
            if "owner" in record:
                graph["relationships"].append({"from": record["owner"], "type": "contains", "to": key})
            for field, value in fields.items():
                source = {"path": redactor.redact_text(config_name), "field": f"{key}.{field}"}
                claims.append(claim(key, canonical_field(field),
                                    value, source))
    groups = data.get("artifacts", [])
    for group in groups:
        graph["components"].append({"kind": "artifacts", "id": group["id"], "revision_id": digest(group["include"])})
        graph["relationships"].append({"from": group["owner"], "type": "contains", "to": group["id"]})
    graph["relationships"] = list({digest(r): r for r in graph["relationships"]}.values())

    return graph, claims


def _observations(config, data, evidence, redactor):
    selected = defaultdict(dict)
    observations = []
    for file in evidence.artifacts:
        for owner, group in evidence.ownership[file.path]:
            observations.append(artifact_record(file, owner, group, redactor))
            selected[owner][file.path] = file

    sources = defaultdict(list)
    declaration_ids = {f"dependencies[{i}]": row["id"] for i, row in enumerate(data.get("dependencies", []))}
    for ref in evidence.dependencies:
        name = dict(ref.values).get("path")
        if name:
            if config.graph:
                ref_id = ref.object_id
            else:
                ref_id = declaration_ids[ref.source.field]
            sources[name].append(ref_id)
    for package in evidence.dependency_packages:
        info = redactor.redact_json(asdict(package))
        source = info.pop("source")
        ecosystem = "conda" if package.source_type == "conda" else "pypi"
        logical = digest([ecosystem, info["name"]])
        revision = digest(info)
        observations.append(dict(kind="dependency", logical_id=logical, revision_id=revision,
                                 occurrence_id=digest([logical, source, revision]), source=source,
                                 references=sorted(sources[package.source.path]), **info))
    if evidence.generation_marker:
        observations.append(dict(kind="generation", **redactor.redact_json(asdict(evidence.generation_marker))))
    for ref in evidence.git:
        observations.append({"kind": "git", "reference": redactor.redact_json(ref.to_json())})

    return observations, selected


def _subject_views(models, graph, selected, evidence, claims, redactor):
    views = {}
    links = defaultdict(set)
    for edge in graph["relationships"]:
        links[edge["from"]].add(edge["to"])
    references = {section: {r.object_id: r for r in getattr(evidence, section)} for section in SECTIONS}
    by_path = defaultdict(list)
    for index, package in enumerate(evidence.dependency_packages):
        by_path[package.source.path].append(index)
    for model in models:
        key = model["id"]
        artifacts = tuple(selected[key].values())
        local = tuple(c for c in evidence.model_claims if not c.subject or c.subject == key)
        for c in local:
            if c.origin != "declared":
                value = list(c.original) if c.original else c.value
                if c.origin == "observed" and c.field in ("tensor_count", "format_version", "file_type", "quantization_version"):
                    value = int(c.value)
                if c.source.collector == "shard_index" and c.field.endswith("_count"):
                    value = int(c.value)
                claims.append(claim(key, c.field, value, c.source.to_json(), c.origin,
                                    "conflict" if c.conflict else "reported"))
        if len(models) == 1:
            metadata = evidence.model_metadata
            if metadata and "model_card" not in model:
                discovered = dict(metadata[0].values).get("model_card")
                if discovered:
                    claims.append(claim(key, "model_card", discovered, {"path": discovered}, "observed"))
        else:
            fields = scalar_fields(model)
            metadata = (DeclaredReference("model", str(fields.get("name", key)),
                                          tuple(sorted((k, str(v)) for k, v in redactor.redact_json(fields).items())),
                                          SourceLocation("<config>", key, "config")),)
        refs = {}
        for section, index in references.items():
            refs[section] = (getattr(evidence, section) if len(models) == 1 else
                             tuple(sorted(index[k] for k in links[key] if k in index)))
        files = {dict(r.values).get("path") for r in refs["dependencies"]}
        positions = sorted(i for path in files for i in by_path.get(path, ()))
        packages = tuple(evidence.dependency_packages[i] for i in positions)
        views[key] = replace(evidence, artifacts=artifacts, ownership={}, model_metadata=metadata, model_claims=local,
                             dependency_packages=packages, **refs)
    return views


def assemble(config, evidence, redactor):
    data = config.graph or from_legacy(config.data)
    config_name = config.path.relative_to(Path(evidence.target_root)).as_posix() if config.path else "<config>"
    graph, claims = _declarations(data, config_name, redactor)
    observations, selected = _observations(config, data, evidence, redactor)
    views = _subject_views(data["models"], graph, selected, evidence, claims, redactor)
    return finish(graph, claims, observations), views
