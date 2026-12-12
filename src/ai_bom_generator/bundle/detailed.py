"""Explain changes in collected evidence without comparing export projections."""
from collections import Counter, defaultdict

from ai_bom_generator.bundle.graph import digest
from ai_bom_generator.bundle.compare import records
from ai_bom_generator.bundle.snapshot import VerifiedBundle
from ai_bom_generator.review.diff import _matches, record_changes
from ai_bom_generator.security import Redactor


def _artifacts(bundle):
    return defaultdict(dict, {key: {row["path"]: row["content_id"] for row in rows}
                              for key, rows in bundle.artifacts.items()})


def _artifact_changes(left, right):
    previous, current = _artifacts(left), _artifacts(right)
    for owner, group in sorted(previous.keys() | current.keys()):
        old, new = previous[owner, group], current[owner, group]
        base = dict(category="artifact", owner=owner, name=group)
        for path in sorted(old.keys() & new.keys()):
            if old[path] != new[path]:
                yield dict(base, change="content-changed", path=path, before=old[path], after=new[path])
        removed, added = defaultdict(list), defaultdict(list)
        for path in sorted(old.keys() - new.keys()):
            removed[old[path]].append(path)
        for path in sorted(new.keys() - old.keys()):
            added[new[path]].append(path)
        for content in sorted(removed.keys() | added.keys()):
            before, after = removed[content], added[content]
            if len(before) == len(after) == 1:
                yield dict(base, change="moved", content_id=content, before=before[0], after=after[0])
            else:
                for path in before:
                    yield dict(base, change="removed", content_id=content, path=path)
                for path in after:
                    yield dict(base, change="added", content_id=content, path=path)


def _claims(bundle):
    groups = defaultdict(list)
    for key, rows in bundle.claims.items():
        for row in rows:
            if row["origin"] != "assessed":
                groups[key].append(row)
    return groups


def _claim_changes(left, right):
    previous, current = _claims(left), _claims(right)
    for subject, field in sorted(previous.keys() | current.keys()):
        old, new = previous[subject, field], current[subject, field]
        before = sorted(r["evidence_id"] for r in old)
        after = sorted(r["evidence_id"] for r in new)
        if before == after:
            continue
        base = dict(category="metadata", name=f"{subject}:{field}", before=before, after=after)
        changes = []
        previous_status = {r["status"] for r in old}
        current_status = {r["status"] for r in new}
        if "conflict" in current_status - previous_status:
            changes.append("conflict-introduced")
        if not old:
            changes.append("added")
        elif not new:
            changes.append("evidence-lost")
        else:
            def origins(rows):
                return Counter((r["origin"], digest(r["source"])) for r in rows)
            def values(rows):
                return Counter(digest(r["value"]) for r in rows if r["status"] in ("reported", "conflict"))
            if sum(values(old).values()) > sum(values(new).values()):
                changes.append("evidence-lost")
            if origins(old) != origins(new):
                changes.append("origin-changed")
            if not changes or (values(old) != values(new) and not set(changes) & {"evidence-lost", "conflict-introduced"}):
                changes.append("changed")
        for change in changes:
            yield dict(base, change=change)


def detailed_diff(previous, current, policies, *, impact=False):
    return detailed_snapshots(VerifiedBundle.read(previous), VerifiedBundle.read(current), policies, impact=impact)


def detailed_snapshots(left: VerifiedBundle, right: VerifiedBundle, policies, *, impact=False):
    names = {r["logical_id"]: r["name"] for p in (left, right)
             for r in p.observations.get("dependency", ())}
    changes, references = [], {}
    for change, old_record, new_record in record_changes(records(left, detailed=True), records(right, detailed=True)):
        if change["category"] == "dependency":
            if impact:
                references[len(changes)] = (new_record or old_record)["references"]
            change["logical_id"] = change["name"]
            change["name"] = names[change["logical_id"]]
        changes.append(change)
    changes.extend(_artifact_changes(left, right))
    changes.extend(_claim_changes(left, right))
    old, new = left.edges.keys(), right.edges.keys()
    for key in sorted(old ^ new):
        start, relation, end = key
        edge = {"from": start, "type": relation, "to": end}
        changes.append(dict(category="reference", name=":".join(key), change="relationship-changed",
                            operation="added" if key in new else "removed", edge=edge, evidence_id=digest(edge)))
    blocked = any(_matches(c, policies) or c["change"] in policies or
                  (c["change"] == "evidence-lost" and "evidence-loss" in policies) for c in changes)
    result = {"previous": left.identity, "current": right.identity, "status": "blocked" if blocked else "changed" if changes else "unchanged",
            "counts": dict(Counter(c["change"] for c in changes)), "changes": Redactor("strict").redact_json(changes)}
    if impact:
        from ai_bom_generator.bundle.impact import change_impact
        result["impact"] = change_impact(left, right, changes, references)
    return result
