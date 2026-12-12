"""Check field values in the exact export projections parsed by bundle verification."""
from collections import Counter, defaultdict
import json

from ai_bom_generator.bundle.graph import digest
from ai_bom_generator.bundle.snapshot import VerifiedBundle
from ai_bom_generator.bundle.store import verified_contents
from ai_bom_generator.review.io import require
from ai_bom_generator.security import Redactor


_SPDX = {
    "name": "name", "license_declared": "aiBom:licenseDeclared", "model_card": "aiBom:modelCard",
    "supplied_by": "suppliedBy", "supplier": "suppliedBy", "publisher": "suppliedBy",
    "download_location": "downloadLocation", "download_url": "downloadLocation", "uri": "downloadLocation",
    "release_time": "aiBom:releaseTime", "release_date": "aiBom:releaseTime",
}
_FIELDS = {
    "cyclonedx-json-1.7": {"name": "name", "version": "version", "description": "description", "publisher": "publisher"},
    "spdx-ai": {**_SPDX, "version": "packageVersion"},
    "spdx-json-3.0.1": {**_SPDX, "version": "software_packageVersion", "domain": "ai_domain",
                        "limitation": "ai_limitation", "information_about_training": "ai_informationAboutTraining",
                        "information_about_application": "ai_informationAboutApplication"},
}
_KINDS = {"datasets": "dataset", "dependencies": "dependency", "training": "training", "prompts": "prompt", "evals": "eval"}


def _compare(expected, actual, transformed=False):
    if not actual:
        return "missing"
    if expected in actual:
        return "transformed" if transformed else "preserved"
    if str(expected) in actual or [expected] in actual:
        return "transformed"
    if isinstance(expected, tuple) and all(isinstance(x, str) for x in expected):
        if ",".join(sorted(set(expected))) in actual:
            return "transformed"
    return "mismatch"


def _model(row, fmt, bom, payload):
    field, value = row["field"], row["value"]
    source = row["source"]
    if row["origin"] != "declared" and source.get("field"):
        key = f'{field} [{source["path"]}#{source["field"]}]'
        records = bom.records.get(("metadata", key), ())
        return "modelEvidence", _compare(value, [r["value"] for r in records if r.get("origin") == row["origin"]], True)
    original = source.get("field", "").partition(".")[2] or field
    target = _FIELDS[fmt].get(original)
    if fmt == "cyclonedx-json-1.7":
        if isinstance(value, (tuple, dict)):
            return None, "unsupported"
        if target and value not in ("", "NOASSERTION"):
            model = payload["metadata"]["component"]
            return target, _compare(value, [model[target]] if target in model else [])
        target = original
    if not target or isinstance(value, (tuple, dict)):
        return None, "unsupported"
    values = [r["value"] for r in bom.records.get(("metadata", target), ())]
    transformed = target.startswith("aiBom:") or (fmt == "cyclonedx-json-1.7" and original not in _FIELDS[fmt])
    return ("ai-bom:model:" + original if fmt == "cyclonedx-json-1.7" else target,
            _compare(value, values, transformed))


def _projection(bundle, subject, fmt, payload, bom):
    cdx = fmt == "cyclonedx-json-1.7"
    prefix = "ai-bom:" if cdx else "aiBom:"
    refs = defaultdict(list)
    packages = Counter()
    for (kind, name), records in bom.records.items():
        for record in records:
            if kind == "reference":
                refs[name.partition(":")[0]].append(record)
            elif kind == "dependency":
                source = record.get("ai-bom:dependency:source-path" if cdx else "aiBom:sourcePath")
                require(isinstance(source, str), "INVALID_BOM", "bom")
                packages[name, source, record["version"]] += 1
    package_sources = {k[:2] for k in packages}
    findings = []

    def add(node, field, identity, target, status):
        findings.append(dict(node=node, field=field, evidence_id=identity, target=target, status=status))

    for row in bundle.subject_claims.get(subject, ()):
        if row["origin"] != "assessed":
            add(subject, row["field"], row["evidence_id"], *_model(row, fmt, bom, payload))
    linked = {e["to"] for e in bundle.forward.get(subject, ())}
    single = len(bundle.models) == 1
    for node in bundle.graph["components"]:
        key = node["id"]
        if node["kind"] not in _KINDS or (not single and key not in linked):
            continue
        candidates = refs[_KINDS[node["kind"]]]
        rows = bundle.subject_claims.get(key, ())
        records = [r for r in candidates if r.get(prefix + "id") == key]
        if not records:
            # Legacy bundles lack reference IDs. Only use an unambiguous name/path witness.
            legacy = [r for r in candidates if prefix + "id" not in r]
            records = [r for r in legacy if any(c["field"] in ("name", "path", "artifact") and
                       r.get(prefix + ("path" if c["field"] == "artifact" else c["field"])) == c["value"]
                       for c in rows)]
        for row in rows:
            field = row["field"]
            target = prefix + ("path" if field == "artifact" else field)
            if isinstance(row["value"], (tuple, dict)) or len(records) > 1:
                status = "unsupported"
            else:
                status = _compare(row["value"], [r[target] for r in records if target in r], True)
            add(key, field, row["evidence_id"], target, status)
    for row in bundle.observations.get("artifact", ()):
        if row["owner"] == subject:
            # Verification has already required exact equality of (path, size, digest).
            add(row["logical_id"], "artifact.sha256", row["occurrence_id"],
                "hashes" if cdx else "verifiedUsing", "preserved")
    for row in bundle.observations.get("dependency", ()):
        if not single and linked.isdisjoint(row["references"]):
            continue
        require(isinstance(row["source"].get("path"), str), "INVALID_DEPENDENCY", "observations")
        key = (row["name"], row["source"]["path"], row["version"])
        status = "missing"
        if packages[key]:
            packages[key] -= 1
            status = "preserved"
        elif key[:2] in package_sources:
            status = "mismatch"
        add(row["logical_id"], "package.name-version-source", row["occurrence_id"],
            "library" if cdx else "software_Package", status)
    for row in bundle.observations.get("git", ()):
        ref = row.get("reference")
        require(isinstance(ref, dict) and isinstance(ref.get("values"), dict), "INVALID_GIT", "observations")
        for field, value in ref["values"].items():
            if cdx:
                target = "ai-bom:git:" + field
                values = [r["value"] for r in bom.records.get(("metadata", target), ())]
            else:
                target = "aiBom:" + field
                values = [r[target] for r in refs["git"] if target in r]
            add(subject, "git." + field, digest(row), target, _compare(value, values, True))
    for row in bundle.observations.get("generation", ()):
        require("path" in row and "digest" in row, "INVALID_GENERATION", "observations")
        for field, suffix in (("path", "path" if cdx else "Path"), ("digest", "sha-256" if cdx else "Sha256")):
            target = ("ai-bom:generation-marker:" if cdx else "aiBom:generationMarker") + suffix
            values = [r["value"] for r in bom.records.get(("metadata", target), ())]
            add(subject, "generation." + field, digest(row), target, _compare(row[field], values, True))
    for edge in bundle.forward.get(subject, ()):
        add(edge["to"], "relationship." + edge["type"], digest(edge), None, "unsupported")
    return dict(subject=subject, format=fmt, counts=dict(Counter(f["status"] for f in findings)), fields=findings)


def inspect_mapping(root):
    parsed = {}
    parts, report, exports, *_ = verified_contents(root, parsed=parsed)
    bundle = VerifiedBundle.from_checked(parts, report)
    rows = [_projection(bundle, key[0], key[1], payload, parsed[key]) for key, payload in sorted(exports.items())]
    return Redactor("strict").redact_json(dict(schema_version="ai-bom-mapping/v1", evidence_id=bundle.identity,
                                              status="inspected", exit_code=0, exports=rows))


def print_mapping(report):
    for item in report["exports"]:
        print(item["subject"], item["format"], json.dumps(item["counts"], sort_keys=True))
        for row in item["fields"]:
            print(" ", row["status"], row["node"], json.dumps(row["field"]), "->", json.dumps(row["target"]))
