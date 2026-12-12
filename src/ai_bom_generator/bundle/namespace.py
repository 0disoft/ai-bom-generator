"""Map graph identifiers without replacing user values, file paths or package identities."""
from collections import defaultdict

from ai_bom_generator.bundle.graph import digest
from ai_bom_generator.review.io import require


def _qualified(namespace, key):
    name = f"{namespace}-{key}"
    return name if len(name) <= 64 else name[:39] + "-" + digest([namespace, key])[:24]


def _proofs(parts):
    proofs = defaultdict(list)
    for row in parts["claims"]["claims"]:
        proofs[row["subject"]].append(digest({k: v for k, v in row.items()
                                              if k not in ("subject", "source", "evidence_id")}))
    for row in parts["observations"]["observations"]:
        if row["kind"] == "dependency":
            for key in row["references"]:
                proofs[key].append(row["occurrence_id"])
        elif row["kind"] == "artifact":
            proofs[row["logical_id"]].append(digest([row["path"], row["size"], row["content_id"]]))
    return proofs


class Names:
    def __init__(self, scoped, groups):
        self.scoped = scoped
        self.members = {}
        self.shared = set()
        self.signatures = {}
        self.destinations = set()
        self.endpoints = {}
        for group in groups:
            target = group["id"]
            members = group["members"]
            require(target not in self.shared and len({m.split(".")[0] for m in members}) == len(members),
                    "INVALID_SHARE", "compose")
            self.shared.add(target)
            for member in members:
                require(member not in self.members, "INVALID_SHARE", "compose")
                self.members[member] = target

    def register(self, namespace, parts, graph):
        mapping = {}
        proofs = _proofs(parts) if self.members else {}
        for section in ("subjects", "components"):
            for node in parts["graph"][section]:
                old = node["id"]
                endpoint = f"{namespace}.{old}" if self.scoped else old
                target = self.members.get(endpoint)
                if target:
                    require(section == "components", "CANNOT_SHARE_MODEL", "compose")
                    signature = (node["kind"], node["revision_id"], sorted(proofs.get(old, ())))
                    require(self.signatures.setdefault(target, signature) == signature, "SHARED_MISMATCH", "compose")
                else:
                    target = _qualified(namespace, old) if self.scoped else old
                    require(target not in self.shared and target not in self.destinations, "DUPLICATE_ID", "graph")
                if target not in self.destinations:
                    graph[section].append(dict(node, id=target))
                    self.destinations.add(target)
                mapping[old] = target
                self.endpoints[endpoint] = (namespace, target)
        return mapping

    def resolve(self, links):
        require(self.members.keys() <= self.endpoints.keys(), "UNKNOWN_SHARED_MEMBER", "compose")
        result = []
        for link in links:
            start, end = link["from"], link["to"]
            require(start in self.endpoints and end in self.endpoints, "INVALID_LINK", "compose")
            left, source = self.endpoints[start]
            right, target = self.endpoints[end]
            require(left != right, "INVALID_LINK", "compose")
            result.append({"from": source, "type": link["type"], "to": target})
        return result


def remap(parts, mapping, warnings):
    for edge in parts["graph"]["relationships"]:
        for field in ("from", "to"):
            edge[field] = mapping[edge[field]]
    for row in parts["claims"]["claims"]:
        row.pop("evidence_id")
        row["subject"] = mapping[row["subject"]]
        # Keep the recorded source locator in the input project's coordinates.
        row["evidence_id"] = digest(row)
    for row in parts["observations"]["observations"]:
        if row["kind"] == "dependency":
            row["references"] = sorted(mapping[key] for key in row["references"])
        elif row["kind"] == "artifact":
            row["owner"] = mapping[row["owner"]]
            row["logical_id"] = mapping[row["logical_id"]]
            row["occurrence_id"] = digest([row["owner"], row["logical_id"], row["path"]])
    for warning in warnings:
        key, sep, field = warning["object_id"].partition(":")
        if key in mapping and warning["object_kind"] in ("model", "dependency", "dataset", "prompt", "eval", "training"):
            warning["object_id"] = mapping[key] + sep + field
