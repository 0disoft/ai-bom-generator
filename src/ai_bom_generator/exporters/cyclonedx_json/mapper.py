# llmnav/1 module
# id=aibom.export.cyclonedx
# role=Map normalized evidence into a redacted CycloneDX JSON 1.7 ML-BOM with stable component references and schema validation.
# owns=CycloneDX component mapping|stable bom references|CycloneDX schema validation
# excludes=evidence collection|output file writing
# search=export cyclonedx 1.7|machine learning bom|validate bom references
# invariant=Every emitted component has a unique stable bom-ref and the redacted document passes the bundled CycloneDX 1.7 schema.
# stability=contract
# /llmnav
from __future__ import annotations

from hashlib import sha256
import json
import re
from urllib.parse import quote, urlsplit

from ai_bom_generator.domain.dependency import DependencyPackage
from ai_bom_generator.domain.evidence import NormalizedEvidence
from ai_bom_generator.errors import ExporterError
from ai_bom_generator.exporters.cyclonedx_schema import validate_cyclonedx_1_7
from ai_bom_generator.exporters.package_identity import pypi_purl
from ai_bom_generator.security import Redactor


SUPPORTED_FORMAT = "cyclonedx-json-1.7"


def export_cyclonedx_json(evidence: NormalizedEvidence, redactor: Redactor) -> dict[str, object]:
    components: list[dict[str, object]] = []
    for artifact in evidence.artifacts:
        components.append(
            {
                "type": "file",
                "name": artifact.path,
                "bom-ref": f"artifact:{artifact.path}",
                "hashes": [{"alg": "SHA-256", "content": artifact.digest}],
                "properties": [
                    {"name": "ai-bom:selected-by", "value": artifact.selected_by},
                    {"name": "ai-bom:size", "value": str(artifact.size)},
                ],
            }
        )

    for reference in [*evidence.dependencies, *evidence.datasets, *evidence.prompts, *evidence.evals, *evidence.training]:
        components.append(
            {
                "type": "data",
                "name": reference.object_id,
                "bom-ref": f"{reference.kind}:{reference.object_id}",
                "properties": [
                    {"name": f"ai-bom:{key}", "value": value}
                    for key, value in sorted(reference.values)
                ],
            }
        )

    for package in evidence.dependency_packages:
        component: dict[str, object] = {
            "type": "library",
            "name": package.name,
            "bom-ref": _dependency_package_ref(package.identity_key()),
            "properties": _dependency_package_properties(package),
        }
        if package.version:
            component["version"] = package.version
        if purl := pypi_purl(package):
            component["purl"] = purl
        if distributions := _distributions(package):
            component["externalReferences"] = distributions
        components.append(component)

    bom = {
        "bomFormat": "CycloneDX",
        "specVersion": "1.7",
        "version": 1,
        "metadata": {"component": _model_component(evidence, redactor)},
        "components": sorted(components, key=lambda item: str(item.get("bom-ref", ""))),
    }
    redacted = redactor.redact_json(bom)
    if not isinstance(redacted, dict):
        raise ExporterError("CycloneDX exporter produced a non-object BOM.", "exporter")
    if evidence.model_claims:
        # Mask structured values before encoding. Redacting the serialized
        # property as text can consume JSON delimiters after query parameters.
        claims = redactor.redact_json([claim.to_json() for claim in evidence.model_claims])
        properties = redacted["metadata"]["component"]["properties"]
        properties.append({"name": "ai-bom:model-evidence", "value": json.dumps(claims, sort_keys=True, ensure_ascii=False)})
        properties.sort(key=lambda item: item["name"])
    _validate_unique_bom_refs(redacted)
    validate_cyclonedx_1_7(redacted)
    return redacted


def _model_component(evidence: NormalizedEvidence, redactor: Redactor) -> dict[str, object]:
    model = evidence.model_metadata[0] if evidence.model_metadata else None
    values = dict(model.values) if model else {}
    component: dict[str, object] = {
        "type": "machine-learning-model",
        "name": model.object_id if model else "unnamed-model",
        "properties": _model_properties(evidence),
    }
    for field in ("version", "description", "publisher"):
        if values.get(field) and values[field] != "NOASSERTION":
            component[field] = values[field]
    parameters = {
        field: values[key] for key, field in (
            ("task", "task"), ("architecture_family", "architectureFamily"),
            ("model_architecture", "modelArchitecture"),
        ) if values.get(key)
    }
    if parameters:
        component["modelCard"] = {"modelParameters": parameters}
    if path := values.get("model_card"):
        component["externalReferences"] = [{
            "type": "model-card", "url": quote(redactor.redact_text(path), safe="/"),
            "comment": "Relative to the model project root.",
        }]
    return component


def _distributions(package: DependencyPackage) -> list[dict]:
    """Keep a lockfile digest attached only to its own distribution URL."""
    algorithms = {"sha256": ("SHA-256", 64), "sha384": ("SHA-384", 96), "sha512": ("SHA-512", 128)}
    grouped: dict[str, dict[str, set[str]]] = {}
    for record in package.package_source.artifact_hashes:
        url = record.locator
        if not url or "REDACTED" in url or any(c.isspace() for c in url):
            continue
        try:
            parsed = urlsplit(url)
            if (parsed.scheme != "https" or not parsed.hostname or parsed.username is not None
                    or parsed.query or parsed.fragment or parsed.port not in (None, 443)):
                continue
        except ValueError:
            continue
        spec = algorithms.get(record.algorithm.lower().replace("-", ""))
        if spec and len(record.value) == spec[1] and re.fullmatch("[0-9a-fA-F]+", record.value):
            grouped.setdefault(url, {}).setdefault(spec[0], set()).add(record.value.lower())
    return [
        {"type": "distribution", "url": url, "hashes": [
            {"alg": alg, "content": next(iter(values))} for alg, values in sorted(hashes.items())
        ]}
        for url, hashes in sorted(grouped.items()) if all(len(values) == 1 for values in hashes.values())
    ]


def _dependency_package_ref(identity_key: str) -> str:
    digest = sha256(identity_key.encode("utf-8")).hexdigest()[:24]
    return f"dependency-package:{digest}"


def _dependency_package_properties(package: DependencyPackage) -> list[dict[str, str]]:
    properties = [
        {"name": "ai-bom:dependency:lockfile-format", "value": package.lockfile_format},
        {"name": "ai-bom:dependency:requirement", "value": package.requirement},
        {"name": "ai-bom:dependency:source-path", "value": package.source.path},
        {"name": "ai-bom:dependency:source-type", "value": package.source_type},
    ]
    if package.marker:
        properties.append({"name": "ai-bom:dependency:marker", "value": package.marker})
    if package.source_locator:
        properties.append({"name": "ai-bom:dependency:source-locator", "value": package.source_locator})
    if package.package_source.channel:
        properties.append({"name": "ai-bom:dependency:source-channel", "value": package.package_source.channel})
    if package.package_source.index:
        properties.append({"name": "ai-bom:dependency:source-index", "value": package.package_source.index})
    if package.package_source.platform:
        properties.append({"name": "ai-bom:dependency:source-platform", "value": package.package_source.platform})
    if package.package_source.revision:
        properties.append({"name": "ai-bom:dependency:source-revision", "value": package.package_source.revision})
    for index, artifact_hash in enumerate(package.package_source.artifact_hashes):
        prefix = f"ai-bom:dependency:artifact:{index}"
        properties.append(
            {
                "name": f"{prefix}:hash",
                "value": f"{artifact_hash.algorithm}:{artifact_hash.value}",
            }
        )
        if artifact_hash.locator:
            properties.append({"name": f"{prefix}:locator", "value": artifact_hash.locator})
    if package.extras:
        properties.append({"name": "ai-bom:dependency:extras", "value": ",".join(package.extras)})
    return sorted(properties, key=lambda item: item["name"])


def _model_properties(evidence: NormalizedEvidence) -> list[dict[str, str]]:
    properties: list[dict[str, str]] = [
        {"name": "ai-bom:completeness-status", "value": evidence.completeness_status},
        {"name": "ai-bom:warning-count", "value": str(evidence.warning_count)},
    ]
    if evidence.generation_marker:
        properties.extend(
            [
                {"name": "ai-bom:generation-marker:path", "value": evidence.generation_marker.path},
                {
                    "name": "ai-bom:generation-marker:sha-256",
                    "value": evidence.generation_marker.digest,
                },
            ]
        )
    for reference in evidence.model_metadata:
        for key, value in reference.values:
            properties.append({"name": f"ai-bom:model:{key}", "value": value})
    for reference in evidence.git:
        for key, value in reference.values:
            properties.append({"name": f"ai-bom:git:{key}", "value": value})
    return sorted(properties, key=lambda item: item["name"])


def _validate_unique_bom_refs(bom: dict[str, object]) -> None:
    components = bom.get("components", [])
    if not isinstance(components, list):
        return

    seen: set[str] = set()
    for component in components:
        if not isinstance(component, dict):
            continue
        bom_ref = component.get("bom-ref")
        if not isinstance(bom_ref, str):
            continue
        if bom_ref in seen:
            raise ExporterError(f"CycloneDX exporter produced duplicate bom-ref: {bom_ref}", "exporter")
        seen.add(bom_ref)
