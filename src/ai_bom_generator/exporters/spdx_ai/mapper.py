# llmnav/1 module
# id=aibom.export.spdx-ai
# role=Map normalized evidence into a redacted partial SPDX 3.0.1 AI Profile preview with explicit unavailable fields.
# owns=SPDX AI graph mapping|stable SPDX identifiers|preview schema validation
# excludes=full SPDX conformance claims|evidence collection
# search=export spdx ai preview|spdx 3.0.1 profile|unavailable ai fields
# invariant=The preview never fabricates unavailable evidence and every emitted SPDX element retains a unique stable identifier.
# stability=contract
# /llmnav
from __future__ import annotations

from importlib import resources

from ai_bom_generator import __version__
from ai_bom_generator.domain.dependency import DependencyPackage
from ai_bom_generator.domain.evidence import NormalizedEvidence
from ai_bom_generator.errors import ExporterError
from ai_bom_generator.exporters.spdx_common import (
    SPDX_NAMESPACE, all_declared_references, model_fields, model_name,
    package_fields, reference_element, stable_spdx_id, validate_unique_spdx_ids,
)
from ai_bom_generator.security import Redactor
from ai_bom_generator.validation import SchemaValidationError, validate_with_schema


SUPPORTED_FORMAT = "spdx-ai"
_SPDX_SPEC_VERSION = "3.0.1"
_SPDX_CONTEXT = "https://spdx.org/rdf/3.0.1/spdx-context.jsonld"
_SPDX_CORE_PROFILE = "https://spdx.org/rdf/3.0.1/terms/Core"
_SPDX_SOFTWARE_PROFILE = "https://spdx.org/rdf/3.0.1/terms/Software"
_SPDX_AI_PROFILE = "https://spdx.org/rdf/3.0.1/terms/AI"
_SPDX_NO_ASSERTION = "https://spdx.org/rdf/3.0.1/terms/Core/NoAssertionElement"
_LOCAL_SCHEMA = "aibom-spdx-ai-preview.schema.json"


def export_spdx_ai(evidence: NormalizedEvidence, redactor: Redactor) -> dict[str, object]:
    creation_info_id = f"{SPDX_NAMESPACE}:creation-info"
    tool_id = f"{SPDX_NAMESPACE}:tool"
    model_id = f"{SPDX_NAMESPACE}:model"
    references = all_declared_references(evidence)
    reference_elements = [reference_element(reference, creation_info_id) for reference in references]
    dependency_package_elements = [
        _dependency_package_element(package, creation_info_id) for package in evidence.dependency_packages
    ]
    artifact_elements = [
        {
            "type": "software_File",
            "spdxId": stable_spdx_id("artifact", artifact.path),
            "name": artifact.path,
            "creationInfo": creation_info_id,
            "verifiedUsing": [
                {
                    "algorithm": artifact.digest_algorithm.upper().replace("-", ""),
                    "hashValue": artifact.digest,
                }
            ],
            "aiBom:path": artifact.path,
            "aiBom:selectedBy": artifact.selected_by,
            "aiBom:sizeBytes": artifact.size,
        }
        for artifact in evidence.artifacts
    ]
    related_ids = sorted(
        [
            *[str(item["spdxId"]) for item in artifact_elements],
            *[str(item["spdxId"]) for item in dependency_package_elements],
            *[str(item["spdxId"]) for item in reference_elements],
        ]
    )

    graph: list[dict[str, object]] = [
        {
            "type": "SpdxDocument",
            "spdxId": f"{SPDX_NAMESPACE}:document",
            "name": f"AI-BOM for {model_name(evidence)}",
            "specVersion": _SPDX_SPEC_VERSION,
            "profileConformance": [_SPDX_CORE_PROFILE, _SPDX_SOFTWARE_PROFILE, _SPDX_AI_PROFILE],
            "creationInfo": creation_info_id,
            "rootElement": [model_id],
        },
        {
            "type": "CreationInfo",
            "spdxId": creation_info_id,
            "createdBy": [tool_id],
            "createdUsing": [tool_id],
        },
        {
            "type": "Tool",
            "spdxId": tool_id,
            "name": "ai-bom-generator",
            "packageVersion": __version__,
        },
        _model_package(evidence, creation_info_id, model_id),
        *artifact_elements,
        *dependency_package_elements,
        *reference_elements,
    ]
    if related_ids:
        graph.append(
            {
                "type": "Relationship",
                "spdxId": f"{SPDX_NAMESPACE}:relationship:model-contains-evidence",
                "creationInfo": creation_info_id,
                "from": model_id,
                "relationshipType": "contains",
                "to": related_ids,
            }
        )

    payload = {
        "@context": _SPDX_CONTEXT,
        "@graph": sorted(graph, key=lambda item: str(item.get("spdxId", ""))),
        "aiBom:format": SUPPORTED_FORMAT,
        "aiBom:spdxTarget": "SPDX 3.0.1 AI Profile preview",
        "aiBom:conformance": "partial",
        "aiBom:contract": "docs/contracts/spdx-ai.md",
    }
    redacted = redactor.redact_json(payload)
    if not isinstance(redacted, dict):
        raise ExporterError("SPDX AI exporter produced a non-object BOM.", "exporter")
    validate_unique_spdx_ids(redacted)
    _validate_spdx_ai_preview(redacted)
    return redacted


def _model_package(evidence: NormalizedEvidence, creation_info_id: str, model_id: str) -> dict[str, object]:
    return {
        "type": "ai_AIPackage", "spdxId": model_id, "name": model_name(evidence),
        "creationInfo": creation_info_id, **model_fields(evidence),
    }


def _dependency_package_element(package: DependencyPackage, creation_info_id: str) -> dict[str, object]:
    return {
        "type": "software_Package",
        "spdxId": stable_spdx_id("dependency-package", package.identity_key()),
        "name": package.name,
        "packageVersion": package.version or "NOASSERTION",
        "creationInfo": creation_info_id,
        **package_fields(package),
    }


def _validate_spdx_ai_preview(payload: dict[str, object]) -> None:
    schema = resources.files("ai_bom_generator.exporters.spdx_ai.schema").joinpath(_LOCAL_SCHEMA)
    try:
        with resources.as_file(schema) as schema_path:
            validate_with_schema(payload, schema_path, "AI-BOM SPDX AI preview")
    except SchemaValidationError as exc:
        raise ExporterError(str(exc), "exporter") from exc
