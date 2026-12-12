"""Shared comparison records with distinct basic and detailed identities."""
from ai_bom_generator.bundle.snapshot import VerifiedBundle
from ai_bom_generator.review.bom import Bom
from ai_bom_generator.review.diff import compare_records


def records(bundle: VerifiedBundle, *, detailed=False):
    result = Bom("evidence-graph/v1")
    graph = bundle.graph
    if "coverage" in graph:
        result.add("reference", "coverage:profile", graph["coverage"])
    for node in bundle.nodes.values():
        result.add("reference", node["id"], node if node["kind"] == "artifacts" else {"kind": node["kind"]})
    if not detailed:
        for key, edge in bundle.edges.items():
            result.add("reference", ":".join(key), edge)
        for key, rows in bundle.claims.items():
            for row in rows:
                result.add("metadata", ":".join(key), row)
    for kind, items in bundle.observations.items():
        for item in items:
            if kind == "dependency" and detailed:
                # Ignore physical line numbers and input order.
                result.add(kind, item["logical_id"], {
                    "version": item["version"], "revision": item["revision_id"],
                    "file": item["source"].get("path"), "references": sorted(item["references"]),
                })
            elif kind == "dependency":
                result.add(kind, item["name"], item)
            elif kind == "artifact":
                if not detailed:
                    result.add(kind, f'{item["owner"]}:{item["logical_id"]}:{item["path"]}', item)
            else:
                result.add("reference", "observation:" + kind if detailed else kind, item)
    return result


def compare_snapshots(left: VerifiedBundle, right: VerifiedBundle, policies):
    result = compare_records(records(left), records(right), policies)
    result.update(previous=left.identity, current=right.identity)
    return result


def compare_bundles(previous, current, policies):
    return compare_snapshots(VerifiedBundle.read(previous), VerifiedBundle.read(current), policies)
