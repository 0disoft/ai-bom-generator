"""Model-level explanations of the coverage decision stored in a verified bundle."""
from collections import Counter, defaultdict
from pathlib import Path

from ai_bom_generator.bundle.graph import coverage_state
from ai_bom_generator.bundle.snapshot import VerifiedBundle
from ai_bom_generator.security import Redactor


def _guidance(field, status):
    if status == "satisfied":
        return None
    if status == "conflicted":
        return "Compare the listed sources and reconcile conflicting declarations."
    if field.startswith("shard_"):
        return "Check the model's shard index, selected paths and collection warnings."
    return "Declare this field on the model or enable a supported local metadata source."


def report_coverage(root: Path, by_subject: bool) -> dict:
    return snapshot_coverage(VerifiedBundle.read(root), by_subject)


def snapshot_coverage(bundle: VerifiedBundle, by_subject=True):
    graph = bundle.graph
    profile = graph.get("coverage")
    claims = defaultdict(dict)
    for (subject, field), group in bundle.claims.items():
        claims[subject][field] = group
    totals = Counter()
    subjects = []
    incomplete = []
    for key in bundle.models:
        records = claims[key]
        shard_status = next((r["value"] for r in records.get("shard_status", ())
                             if r["source"].get("collector") == "shard_index" and r["origin"] == "parsed"
                             and r["value"] in ("complete", "incomplete")), None)
        if shard_status == "incomplete":
            incomplete.append(key)
        names = profile["fields"] if profile else sorted(records)
        fields = []
        counts = Counter()
        for name in names:
            rows = records.get(name, ())
            state = coverage_state({r["status"] for r in rows})
            counts[state] += 1
            if by_subject:
                sources = [dict(evidence_id=r["evidence_id"], origin=r["origin"], status=r["status"],
                                source={k: v for k, v in r["source"].items()
                                        if k in ("path", "collector", "field") and isinstance(v, str)})
                           for r in rows if r["origin"] != "assessed"]
                fields.append(dict(field=name, status=state, evidence=sources, guidance=_guidance(name, state)))
        totals.update(counts)
        if by_subject:
            subjects.append(dict(id=key, shard_status=shard_status, fields=fields, **_metrics(counts, bool(profile))))
    return Redactor("strict").redact_json(dict(
        status="assessed" if profile else "not-assessed", evidence_id=bundle.identity,
        incomplete_shards=incomplete, profile=profile["profile"] if profile else None,
        subjects=subjects, **_metrics(totals, bool(profile)),
    ))


def _metrics(counts, assessed):
    total = sum(counts.values())
    return dict(required=total if assessed else None, satisfied=counts["satisfied"],
                unknown=counts["unknown"], conflicted=counts["conflicted"],
                completion_percent=round(100 * counts["satisfied"] / total, 2) if assessed and total else None)
