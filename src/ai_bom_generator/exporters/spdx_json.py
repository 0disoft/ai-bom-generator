"""Bounded SPDX 3.0.1 Core/Software/AI mapping from normalized evidence."""
from hashlib import sha256
import json

from ai_bom_generator import __version__
from ai_bom_generator.config.spdx_document import DocumentMetadata
from ai_bom_generator.domain.evidence import NormalizedEvidence
from ai_bom_generator.exporters.package_identity import pypi_purl
from ai_bom_generator.exporters.spdx_common import (
    SPDX_NAMESPACE, all_declared_references, model_fields, model_name, model_values,
    package_fields, reference_element, stable_spdx_id, validate_unique_spdx_ids,
)
from ai_bom_generator.security import Redactor

SUPPORTED_FORMAT = "spdx-json-3.0.1"


def _elements(evidence: NormalizedEvidence, redactor: Redactor) -> list[dict]:
    def comment(fields: dict) -> str:
        return json.dumps(redactor.redact_json(fields), sort_keys=True, ensure_ascii=False)

    details = model_fields(evidence)
    version = details.pop("packageVersion")
    model = {"type": "ai_AIPackage", "spdxId": "model", "name": model_name(evidence),
             "comment": comment(details)}
    if version != "NOASSERTION":
        model["software_packageVersion"] = version
    values = model_values(evidence)
    for key, field in (("domain", "ai_domain"), ("limitation", "ai_limitation"),
                       ("information_about_training", "ai_informationAboutTraining"),
                       ("information_about_application", "ai_informationAboutApplication")):
        if values.get(key):
            model[field] = [values[key]] if key == "domain" else values[key]
    elements = [model]
    for artifact in evidence.artifacts:
        elements.append({
            "type": "software_File", "spdxId": stable_spdx_id("artifact", artifact.path),
            "name": artifact.path,
            "verifiedUsing": [{"type": "Hash", "algorithm": "sha256", "hashValue": artifact.digest}],
            "comment": comment({"aiBom:path": artifact.path, "aiBom:selectedBy": artifact.selected_by,
                                "aiBom:sizeBytes": artifact.size}),
        })
    for package in evidence.dependency_packages:
        element = {
            "type": "software_Package", "spdxId": stable_spdx_id("dependency-package", package.identity_key()),
            "name": package.name, "comment": comment(package_fields(package)),
        }
        if package.version and package.version != "NOASSERTION":
            element["software_packageVersion"] = package.version
        if purl := pypi_purl(package):
            element["externalIdentifier"] = [{"type": "ExternalIdentifier",
                                              "externalIdentifierType": "packageUrl", "identifier": purl}]
        elements.append(element)
    for element in elements:
        for key in element.keys() - {"comment"}:
            element[key] = redactor.redact_json(element[key])
    return elements


def export_spdx_json(evidence: NormalizedEvidence, redactor: Redactor, metadata: DocumentMetadata) -> dict:
    elements = _elements(evidence, redactor)
    references = redactor.redact_json([
        reference_element(ref, f"{SPDX_NAMESPACE}:creation-info") for ref in all_declared_references(evidence)
    ])
    author = redactor.redact_text(metadata.creator_name)
    seed = json.dumps([__version__, elements, references, metadata.created, author, metadata.creator_type],
                      sort_keys=True)
    namespace = "urn:aibom:spdx:" + sha256(seed.encode()).hexdigest() + ":"
    creation = "_:creation"
    creator = namespace + "creator"
    tool = namespace + "tool"
    graph = [
        {"type": "CreationInfo", "@id": creation, "specVersion": "3.0.1",
         "created": metadata.created, "createdBy": [creator], "createdUsing": [tool]},
        {"type": metadata.creator_type, "spdxId": creator, "creationInfo": creation, "name": author},
        {"type": "Tool", "spdxId": tool, "creationInfo": creation, "name": f"ai-bom-generator {__version__}"},
    ]
    for element in elements:
        element["spdxId"] = namespace + sha256(element["spdxId"].encode()).hexdigest()
        element["creationInfo"] = creation
        graph.append(element)
    model_id = elements[0]["spdxId"]
    for kind, relation in (("software_File", "contains"), ("software_Package", "hasEvidence")):
        targets = sorted(item["spdxId"] for item in elements if item["type"] == kind)
        if targets:
            graph.append({"type": "Relationship", "spdxId": namespace + relation,
                          "creationInfo": creation, "from": model_id, "to": targets,
                          "relationshipType": relation, "completeness": "noAssertion"})
    graph.append({"type": "SpdxDocument", "spdxId": namespace + "document",
                  "creationInfo": creation, "rootElement": [model_id],
                  "element": sorted(item["spdxId"] for item in graph if "spdxId" in item),
                  "profileConformance": ["core", "software", "ai"],
                  "comment": json.dumps({"declaredReferences": references,
                                        "mappingScope": "Core/Software/AI; other evidence retained as comments"},
                                       sort_keys=True, ensure_ascii=False)})
    payload = {"@context": "https://spdx.org/rdf/3.0.1/spdx-context.jsonld",
               "@graph": sorted(graph, key=lambda item: item.get("spdxId", item.get("@id", "")))}
    validate_unique_spdx_ids(payload)
    return payload
