"""Shared evidence fields and stable local identifiers for the two SPDX mappings."""
from hashlib import sha256

from ai_bom_generator.domain.dependency import DependencyPackage
from ai_bom_generator.domain.evidence import NormalizedEvidence
from ai_bom_generator.domain.reference import DeclaredReference
from ai_bom_generator.errors import ExporterError

SPDX_NAMESPACE = "urn:ai-bom-generator:spdx-ai"


def model_fields(evidence: NormalizedEvidence) -> dict[str, object]:
    values = model_values(evidence)
    unavailable = _unavailable_spdx_ai_fields(values)
    package: dict[str, object] = {
        "primaryPurpose": "machine-learning-model",
        "summary": "Local AI/ML model project evidence collected by ai-bom-generator.",
        "aiBom:completenessStatus": evidence.completeness_status,
        "aiBom:warningCount": evidence.warning_count,
        "aiBom:unavailableSpdxAiFields": unavailable,
        "aiBom:unsupportedSpdxAiFields": [
            "additionalPurpose",
            "energyConsumption",
            "hyperparameter",
            "metric",
            "safetyRiskAssessment",
            "sensitivePersonalInformation",
            "standardCompliance",
        ],
    }
    if evidence.model_claims:
        package["aiBom:modelEvidence"] = [claim.to_json() for claim in evidence.model_claims]
    if version := values.get("version"):
        package["packageVersion"] = version
    else:
        package["packageVersion"] = "NOASSERTION"
    if license_declared := values.get("license_declared"):
        package["aiBom:licenseDeclared"] = license_declared
    if model_card := values.get("model_card"):
        package["aiBom:modelCard"] = model_card
    if supplied_by := _first_present(values, ("supplied_by", "supplier", "publisher")):
        package["suppliedBy"] = supplied_by
    if download_location := _first_present(values, ("download_location", "download_url", "uri")):
        package["downloadLocation"] = download_location
    if release_time := _first_present(values, ("release_time", "release_date")):
        package["aiBom:releaseTime"] = release_time
    if evidence.generation_marker:
        package["aiBom:generationMarkerPath"] = evidence.generation_marker.path
        package["aiBom:generationMarkerSha256"] = evidence.generation_marker.digest
    return package


def reference_element(reference: DeclaredReference, creation_info_id: str) -> dict[str, object]:
    values = dict(reference.values)
    element: dict[str, object] = {
        "type": "aiBom_Reference",
        "spdxId": stable_spdx_id(reference.kind, reference.object_id),
        "name": reference.object_id,
        "creationInfo": creation_info_id,
        "aiBom:kind": reference.kind,
    }
    for key, value in sorted(values.items()):
        element[f"aiBom:{key}"] = value
    return element


def package_fields(package: DependencyPackage) -> dict[str, object]:
    element: dict[str, object] = {
        "aiBom:lockfileFormat": package.lockfile_format,
        "aiBom:requirement": package.requirement,
        "aiBom:sourcePath": package.source.path,
        "aiBom:sourceType": package.source_type,
    }
    if package.marker:
        element["aiBom:marker"] = package.marker
    if package.source_locator:
        element["aiBom:sourceLocator"] = package.source_locator
    if package.package_source.channel:
        element["aiBom:sourceChannel"] = package.package_source.channel
    if package.package_source.index:
        element["aiBom:sourceIndex"] = package.package_source.index
    if package.package_source.platform:
        element["aiBom:sourcePlatform"] = package.package_source.platform
    if package.package_source.revision:
        element["aiBom:sourceRevision"] = package.package_source.revision
    if package.package_source.artifact_hashes:
        element["aiBom:artifactHashes"] = [
            {
                "algorithm": artifact_hash.algorithm,
                "hashValue": artifact_hash.value,
                **({"locator": artifact_hash.locator} if artifact_hash.locator else {}),
            }
            for artifact_hash in package.package_source.artifact_hashes
        ]
    if package.extras:
        element["aiBom:extras"] = list(package.extras)
    return element


def all_declared_references(evidence: NormalizedEvidence) -> list[DeclaredReference]:
    return sorted([*evidence.dependencies, *evidence.datasets, *evidence.prompts, *evidence.evals, *evidence.training, *evidence.git])


def model_values(evidence: NormalizedEvidence) -> dict[str, str]:
    if not evidence.model_metadata:
        return {}
    return dict(evidence.model_metadata[0].values)


def model_name(evidence: NormalizedEvidence) -> str:
    if evidence.model_metadata:
        return evidence.model_metadata[0].object_id
    return "unnamed-model"


def _first_present(values: dict[str, str], keys: tuple[str, ...]) -> str | None:
    for key in keys:
        value = values.get(key)
        if value:
            return value
    return None


def _unavailable_spdx_ai_fields(values: dict[str, str]) -> list[str]:
    unavailable: list[str] = []
    if not _first_present(values, ("supplied_by", "supplier", "publisher")):
        unavailable.append("suppliedBy")
    if not _first_present(values, ("download_location", "download_url", "uri")):
        unavailable.append("downloadLocation")
    if not _first_present(values, ("release_time", "release_date")):
        unavailable.append("releaseTime")
    return unavailable


def stable_spdx_id(kind: str, object_id: str) -> str:
    digest = sha256(f"{kind}:{object_id}".encode("utf-8")).hexdigest()[:16]
    return f"{SPDX_NAMESPACE}:{kind}:{digest}"


def validate_unique_spdx_ids(payload: dict[str, object]) -> None:
    graph = payload.get("@graph", [])
    if not isinstance(graph, list):
        return
    seen: set[str] = set()
    for item in graph:
        if not isinstance(item, dict):
            continue
        spdx_id = item.get("spdxId")
        if not isinstance(spdx_id, str):
            continue
        if spdx_id in seen:
            raise ExporterError(f"SPDX AI exporter produced duplicate spdxId: {spdx_id}", "exporter")
        seen.add(spdx_id)
