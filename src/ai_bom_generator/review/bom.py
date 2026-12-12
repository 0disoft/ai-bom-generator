"""Project emitted BOMs into stable review identities without graph IDs."""
from __future__ import annotations

from dataclasses import dataclass, field
import re
from pathlib import PurePosixPath, PureWindowsPath

from ai_bom_generator.errors import ExporterError
from ai_bom_generator.exporters.cyclonedx_schema import validate_cyclonedx_1_7
from ai_bom_generator.exporters.spdx_ai.mapper import _validate_spdx_ai_preview
from ai_bom_generator.review.io import ReviewError, decode, require


@dataclass
class Bom:
    format: str
    artifacts: dict[str, tuple[int, str]] = field(default_factory=dict)
    records: dict[tuple[str, str], list[dict]] = field(default_factory=dict)

    def add(self, category, name, data):
        require(isinstance(name, str) and name and isinstance(data, dict))
        self.records.setdefault((category, name), []).append(data)

    def artifact(self, path, size, digest, selected):
        require(isinstance(path, str) and path and path not in self.artifacts)
        require(not PureWindowsPath(path).drive and not path.startswith("/") and "\\" not in path
                and not set(path.split("/")) & {"", ".", ".."} and PurePosixPath(path).as_posix() == path,
                "UNSAFE_PATH", "artifact")
        require(type(size) is int and size >= 0 and re.fullmatch("[a-f0-9]{64}", digest))
        self.artifacts[path] = (size, digest)
        self.add("artifact", path, {"size": size, "digest": digest, "selected_by": selected})

    def model(self, data, claims):
        for key, value in data.items():
            self.add("metadata", key, {"value": value})
        require(isinstance(claims, list))
        for claim in claims:
            source = claim["source"]
            require(isinstance(claim["value"], str) and claim["origin"] in ("parsed", "observed", "declared"))
            key = f'{claim["field"]} [{source["path"]}#{source["field"]}]'
            self.add("metadata", key, claim)


def _properties(item):
    values = {}
    for prop in item["properties"]:
        require(prop["name"] not in values)
        values[prop["name"]] = prop["value"]
    return values


def _cyclonedx(doc):
    require(doc["specVersion"] == "1.7")
    model = doc["metadata"]["component"]
    require(model["type"] == "machine-learning-model")
    props = _properties(model)
    require("ai-bom:completeness-status" in props)
    claims = decode(props.pop("ai-bom:model-evidence", "[]"))
    fields = {k.removeprefix("ai-bom:model:"): v for k, v in props.items()
              if k not in ("ai-bom:warning-count", "ai-bom:completeness-status")}
    fields.setdefault("name", model["name"])
    bom = Bom("cyclonedx-json-1.7")
    bom.model(fields, claims)
    seen = set()
    for item in doc["components"]:
        name, ref = item["name"], item["bom-ref"]
        require(ref not in seen)
        seen.add(ref)
        values = _properties(item)
        if item["type"] == "file":
            expected_ref = "artifact:" + name
            if match := re.fullmatch(r"model:([a-z][a-z0-9_-]{0,63}):[a-f0-9]{64}", model.get("bom-ref", "")):
                from ai_bom_generator.bundle.graph import digest
                expected_ref = "artifact:" + digest([match.group(1), name])
            require(ref == expected_ref and len(item["hashes"]) == 1 and item["hashes"][0]["alg"] == "SHA-256")
            bom.artifact(name, int(values["ai-bom:size"]), item["hashes"][0]["content"], values["ai-bom:selected-by"])
        elif item["type"] == "library":
            require(ref.startswith("dependency-package:") and "ai-bom:dependency:source-path" in values)
            bom.add("dependency", name, {**values, "version": item.get("version"), "purl": item.get("purl")})
        else:
            require(item["type"] == "data" and ":" in ref)
            bom.add("reference", ref, values)
    validate_cyclonedx_1_7(doc)
    return bom


def _spdx(doc):
    require(doc["@context"] == "https://spdx.org/rdf/3.0.1/spdx-context.jsonld")
    preview = doc.get("aiBom:format") == "spdx-ai"
    if preview:
        _validate_spdx_ai_preview(doc)
    bom = Bom("spdx-ai" if preview else "spdx-json-3.0.1")
    elements = {}
    groups = {}
    for node in doc["@graph"]:
        identifier = node.get("spdxId", node.get("@id"))
        require(isinstance(identifier, str) and identifier and identifier not in elements)
        elements[identifier] = node
        groups.setdefault(node["type"], []).append(node)
    for kind in ("ai_AIPackage", "SpdxDocument", "CreationInfo", "Tool"):
        require(len(groups[kind]) == 1)
    model = groups["ai_AIPackage"][0]
    document = groups["SpdxDocument"][0]
    creation = groups["CreationInfo"][0]
    require(document["rootElement"] == [model["spdxId"]] and isinstance(model["name"], str))
    require(groups["Tool"][0]["name"].split()[0] == "ai-bom-generator")
    creation_id = creation["spdxId"] if preview else creation["@id"]
    for node in elements.values():
        if node["type"] != "CreationInfo" and not (preview and node["type"] == "Tool"):
            require(node["creationInfo"] == creation_id)
    require(creation["createdUsing"] == [groups["Tool"][0]["spdxId"]])
    if preview:
        require(document["specVersion"] == "3.0.1")
        references = groups.get("aiBom_Reference", [])
    else:
        require(creation["specVersion"] == "3.0.1" and creation["created"] and creation["createdBy"])
        require(all(elements[ref]["type"] in ("Person", "Organization") for ref in creation["createdBy"]))
        require(set(document["element"]) == set(elements) - {document["spdxId"], creation["@id"]})
        references = decode(document["comment"])["declaredReferences"]

    targets = {}
    for kind in ("software_File", "software_Package", "aiBom_Reference"):
        if kind in groups:
            relation_type = "hasEvidence" if kind == "software_Package" and not preview else "contains"
            targets.setdefault(relation_type, set()).update(item["spdxId"] for item in groups[kind])
    for relation in groups.get("Relationship", []):
        expected = targets.pop(relation["relationshipType"])
        require(relation["from"] == model["spdxId"] and set(relation["to"]) == expected
                and len(relation["to"]) == len(expected))
    require(not targets)

    def details(node):
        data = {k: v for k, v in node.items() if k not in ("type", "creationInfo", "spdxId", "comment")}
        if not preview:
            comment = decode(node["comment"])
            require(isinstance(comment, dict) and not data.keys() & comment.keys())
            data.update(comment)
        return data

    fields = details(model)
    require("aiBom:completenessStatus" in fields)
    for key in ("aiBom:completenessStatus", "aiBom:warningCount", "aiBom:unavailableSpdxAiFields",
                "aiBom:unsupportedSpdxAiFields", "summary", "primaryPurpose"):
        fields.pop(key, None)
    claims = fields.pop("aiBom:modelEvidence", [])
    bom.model(fields, claims)
    for node in groups.get("software_File", []):
        data = details(node)
        digest, = node["verifiedUsing"]
        require(digest["algorithm"].lower().replace("-", "") == "sha256" and node["name"] == data["aiBom:path"])
        bom.artifact(node["name"], data["aiBom:sizeBytes"], digest["hashValue"], data["aiBom:selectedBy"])
    for node in groups.get("software_Package", []):
        data = details(node)
        require("aiBom:sourcePath" in data)
        data["version"] = data.pop("packageVersion" if preview else "software_packageVersion", None)
        require(data["version"] is None or isinstance(data["version"], str))
        bom.add("dependency", node["name"], data)
    for ref in references:
        require(ref["type"] == "aiBom_Reference")
        bom.add("reference", ref["aiBom:kind"] + ":" + ref["name"],
                {k: v for k, v in ref.items() if k.startswith("aiBom:")})
    return bom


def parse_bom(doc: dict) -> Bom:
    try:
        if doc.get("bomFormat") == "CycloneDX":
            return _cyclonedx(doc)
        require("@graph" in doc, "UNSUPPORTED_FORMAT")
        return _spdx(doc)
    except ReviewError:
        raise
    except (KeyError, TypeError, AttributeError, IndexError, ValueError, RecursionError, ExporterError) as exc:
        raise ReviewError("INVALID_BOM", "bom") from exc
