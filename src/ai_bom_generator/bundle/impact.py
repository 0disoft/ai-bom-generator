"""Attribute detailed changes to models using the graph in which each change occurred."""
from collections import defaultdict, deque


def _paths(bundle, model, starts):
    # At most 32 model traversals per snapshot, independent of the number of changes.
    parents = {model: None}
    queue = deque([model])
    while queue:
        node = queue.popleft()
        if node in starts:
            path, relations = [node], []
            while edge := parents[path[-1]]:
                path.append(edge["from"])
                relations.append(edge["type"])
            yield node, path, relations
        for edge in bundle.forward.get(node, ()):
            child = edge["to"]
            if child not in parents:
                parents[child] = edge
                queue.append(child)


def change_impact(previous, current, changes, references):
    starts = {side: defaultdict(lambda: defaultdict(list)) for side in ("previous", "current")}
    for index, change in enumerate(changes):
        removed = change.get("operation", change["change"]) in ("removed", "evidence-lost")
        side = "previous" if removed else "current"
        if change["category"] == "artifact" and change["owner"] != change["name"]:
            starts[side][change["owner"]][change["name"]].append(index)
            continue
        if change["category"] == "dependency":
            nodes = references[index]
        elif "edge" in change:
            # Only the source acquired or lost the edge. Other consumers of its target are unaffected.
            nodes = [change["edge"]["from"]]
        elif change["category"] == "metadata":
            nodes = [change["name"].split(":", 1)[0]]
        else:
            nodes = [change["name"]]
        for node in nodes:
            starts[side][node][None].append(index)

    models = defaultdict(list)
    attributed = set()
    for side, bundle in (("previous", previous), ("current", current)):
        if not starts[side]:
            continue
        for model in bundle.models:
            for node, path, relations in _paths(bundle, model, starts[side]):
                for group, indexes in starts[side][node].items():
                    attributed.update(indexes)
                    witness = [group, *path] if group else path
                    models[model].append(dict(snapshot=side, path=witness,
                                              relationships=["contains", *relations] if group else relations,
                                              scope="direct" if len(witness) <= 2 else "indirect",
                                              change_indexes=indexes))
    return dict(model_count=len(models), models=[
        dict(id=model, scope="direct" if any(p["scope"] == "direct" for p in paths) else "indirect", paths=paths)
        for model, paths in sorted(models.items())
    ], unattributed=sorted(set(range(len(changes))) - attributed))
