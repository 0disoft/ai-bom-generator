"""Directed queries over the validated, explicitly linked part of a bundle."""
from collections import deque
from pathlib import Path

from ai_bom_generator.bundle.graph import digest
from ai_bom_generator.bundle.snapshot import VerifiedBundle
from ai_bom_generator.review.io import require


def trace(root: Path, start: str, *, reverse: bool) -> dict:
    return trace_snapshot(VerifiedBundle.read(root), start, reverse=reverse)


def trace_snapshot(bundle: VerifiedBundle, start: str, *, reverse: bool) -> dict:
    nodes = bundle.nodes
    require(start in nodes, "UNKNOWN_NODE", "graph")
    target = "from" if reverse else "to"
    adjacency = bundle.reverse if reverse else bundle.forward
    linked = bundle.forward.keys() | bundle.reverse.keys()

    # A deterministic shortest witness per node, plus every traversed edge.
    # Multiple parents and non-derivation cycles never expand a node twice.
    queue = deque([start])
    paths = {start: [start]}
    results, edges = [], []
    while queue:
        key = queue.popleft()
        for edge in adjacency.get(key, ()):
            child = edge[target]
            edges.append({**edge, "evidence_id": digest(edge)})
            if child in paths:
                continue
            path = paths[key] + [child]
            paths[child] = path
            queue.append(child)
            results.append({**nodes[child], "distance": len(path) - 1, "path": path,
                            "scope": "direct" if len(path) == 2 else "indirect"})
    unattached = sorted(n["id"] for n in bundle.graph["components"] if n["id"] not in linked)
    return {"status": "ok", "evidence_id": bundle.identity, "root": nodes[start],
            "direction": "reverse" if reverse else "forward", "nodes": results,
            "relationships": edges, "unlinked_components": unattached}
