"""Scope format-specific identifiers to a subject, keeping a reversible crosswalk."""
import json

from ai_bom_generator.bundle.graph import digest
from ai_bom_generator.exporters.spdx_common import SPDX_NAMESPACE, stable_spdx_id
from ai_bom_generator.review.io import require


def subject_ref(subject, evidence_id):
    return f"model:{subject}:{evidence_id}"


def bind(payload, subject, evidence_id):
    """Only rewrite identifier slots. User metadata can equal an old identifier."""
    ref = subject_ref(subject, evidence_id)
    mapping = {}
    if payload.get("bomFormat") == "CycloneDX":
        payload["metadata"]["component"]["bom-ref"] = ref
        for component in payload["components"]:
            old = component["bom-ref"]
            kind = old.split(":", 1)[0]
            token = component["name"] if kind == "artifact" else old
            mapping[old] = component["bom-ref"] = f"{kind}:{digest([subject, token])}"
        return mapping
    for node in payload["@graph"]:
        if old := node.get("spdxId"):
            suffix = ref if node["type"] == "ai_AIPackage" else digest([subject, old])
            mapping[old] = f"{SPDX_NAMESPACE}:{suffix}" if payload.get("aiBom:format") else f"urn:aibom:{suffix}"
    _rewrite_spdx(payload, mapping)
    return mapping


def unbind(payload, mapping):
    """Restore the original component IDs before binding a composed export."""
    inverse = {value: key for key, value in mapping.items()}
    if payload.get("bomFormat") == "CycloneDX":
        for component in payload["components"]:
            component["bom-ref"] = inverse[component["bom-ref"]]
    else:
        _rewrite_spdx(payload, inverse)


def _rewrite_spdx(payload, mapping):
    for node in payload["@graph"]:
        for key in ("spdxId", "from", "creationInfo"):
            if key in node:
                node[key] = mapping.get(node[key], node[key])
        for key in ("createdUsing", "createdBy", "rootElement", "element", "to"):
            if key in node:
                node[key] = [mapping.get(item, item) for item in node[key]]


def check_binding(payload, subject, evidence_id, mapping):
    ref = subject_ref(subject, evidence_id)
    if payload.get("bomFormat") == "CycloneDX":
        require(payload["metadata"]["component"].get("bom-ref") == ref, "SUBJECT_MISMATCH")
        targets = {item["bom-ref"] for item in payload["components"]}
    else:
        model = next(n for n in payload["@graph"] if n["type"] == "ai_AIPackage")
        require(model["spdxId"].endswith(":" + ref), "SUBJECT_MISMATCH")
        targets = {n["spdxId"] for n in payload["@graph"] if "spdxId" in n}
    require(len(mapping) == len(targets) and set(mapping.values()) == targets, "IDENTITY_MISMATCH")


def remap_references(payload, mapping):
    """Only graph declarations have explicit ID properties. Preserve legacy display names."""
    if payload.get("bomFormat") == "CycloneDX":
        for item in payload["components"]:
            if item["type"] != "data":
                continue
            for prop in item.get("properties", []):
                if prop["name"] == "ai-bom:id" and prop["value"] in mapping:
                    new = mapping[prop["value"]]
                    prop["value"] = item["name"] = new
                    item["bom-ref"] = item["bom-ref"].split(":", 1)[0] + ":" + new
        return

    def rewrite(ref):
        old = ref.get("aiBom:id")
        if isinstance(old, str) and old in mapping:
            new = mapping[old]
            ref["name"] = ref["aiBom:id"] = new
            ref["spdxId"] = stable_spdx_id(ref["aiBom:kind"], new)

    ids = {}
    for node in payload["@graph"]:
        if node["type"] == "aiBom_Reference":
            old = node["spdxId"]
            rewrite(node)
            ids[old] = node["spdxId"]
        elif node["type"] == "SpdxDocument" and not payload.get("aiBom:format"):
            comment = json.loads(node["comment"])
            for ref in comment["declaredReferences"]:
                rewrite(ref)
            node["comment"] = json.dumps(comment, sort_keys=True, ensure_ascii=False)
    _rewrite_spdx(payload, ids)
