"""Finite relationship paths and three-valued release predicates."""
from collections import Counter

from ai_bom_generator.bundle.policy_evidence import claim_status, explain_target
from ai_bom_generator.review.io import require


def _walk(bundle, subject, path, kind):
    if not bundle or subject not in bundle.models:
        return {}
    frontier = {subject: [subject]}
    for index, relation in enumerate(path):
        if kind == "artifact" and index == len(path) - 1:
            # A shared group can carry distinct observations for each owner.
            return {(owner, child): witness + [child] for owner, witness in frontier.items()
                    for child in bundle.links.get((owner, relation), ())
                    if bundle.nodes[child]["kind"] == "artifacts"}
        following = {}
        for node, witness in frontier.items():
            for child in bundle.links.get((node, relation), ()):
                following.setdefault(child, witness + [child])
        frontier = following
    return {node: witness for node, witness in frontier.items() if bundle.nodes[node]["kind"] == kind + "s"}


def _files(bundle, path):
    return bundle.artifacts.get((path[-2], path[-1]), ()) if bundle and len(path) >= 2 else ()


def _changed(bundle, path, prior, previous):
    if path != previous:
        return True
    node = path[-1]

    def signature(snapshot):
        return (snapshot.nodes[node], snapshot.subject_claims.get(node, ()), snapshot.forward.get(node, ()),
                _files(snapshot, path) if snapshot.nodes[node]["kind"] == "artifacts" else ())
    return signature(bundle) != signature(prior)


def _test(bundle, prior, path, previous, rule):
    node = path[-1]
    kind, field = rule["require"].split(".")
    rows = bundle.claims.get((node, field), ())
    proofs = [r["evidence_id"] for r in rows]
    if field in ("revision_unchanged", "content_unchanged", "evidence_preserved") and not previous:
        return "unknown", "missing-baseline-evidence", [], ()
    if field == "revision_unchanged":
        ids = [s.nodes[node]["revision_id"] for s in (prior, bundle)]
        same = ids[0] == ids[1]
        return ("allowed" if same else "blocked", "same-revision" if same else "revision-changed",
                ids, bundle.subject_claims.get(node, ()))
    if field == "evidence_preserved":
        def reported(snapshot):
            return [r for r in snapshot.subject_claims.get(node, ()) if r["status"] == "reported"]
        old, new = reported(prior), reported(bundle)
        if not old:
            return "unknown", "missing-baseline-evidence", [], ()
        lost = Counter((r["field"], r["origin"]) for r in old) - Counter((r["field"], r["origin"]) for r in new)
        return ("blocked" if lost else "allowed", "evidence-lost" if lost else "evidence-preserved",
                [r["evidence_id"] for r in old + new], old + new)
    if kind == "artifact":
        files = _files(bundle, path)
        proofs = [r["occurrence_id"] for r in files]
        if field == "content_unchanged":
            old = _files(prior, previous)
            if not old:
                return "unknown", "missing-baseline-evidence", proofs, files
            proofs = [r["content_id"] for r in (*old, *files)]
            same = Counter(r["content_id"] for r in old) == Counter(r["content_id"] for r in files)
            return ("allowed" if same else "blocked", "same-content" if same else "content-changed", proofs, files)
        return ("allowed" if files else "unknown", "observed" if files else "missing-observation", proofs, files)
    status, reason = claim_status(rows, rule.get("origin", []))
    return status, reason, proofs, rows


def _quantify(statuses, mode):
    if not statuses:
        return "unknown"
    if mode == "all":
        return "blocked" if "blocked" in statuses else "unknown" if "unknown" in statuses else "allowed"
    if "allowed" in statuses:
        return "blocked" if mode == "none" else "allowed"
    if "unknown" in statuses:
        return "unknown"
    return "allowed" if mode == "none" else "blocked"


def evaluate_v2(bundle, rules, prior, strict, explain):
    results = []
    budget = 10000
    for rule in rules:
        kind = rule["require"].split(".")[0]
        relations = rule.get("path", [])
        mode = rule.get("quantifier", "all")
        changed = rule.get("changed_only", False)
        for subject in [rule["model_id"]] if "model_id" in rule else bundle.models:
            found = _walk(bundle, subject, relations, kind)
            compare = changed or rule["require"].endswith(("_unchanged", "_preserved"))
            old = _walk(prior, subject, relations, kind) if compare else {}
            targets = []
            for key, path in sorted(found.items()):
                node = path[-1]
                if changed and (not prior or not _changed(bundle, path, prior, old.get(key))):
                    continue
                budget -= 1
                require(budget >= 0, "POLICY_TARGET_LIMIT", "policy")
                status, reason, proofs, rows = _test(bundle, prior, path, old.get(key), rule)
                proofs.extend(bundle.links[path[i], rel][path[i + 1]] for i, rel in enumerate(relations))
                target = dict(target=node, status=status, reason=reason, evidence_ids=sorted(set(proofs)))
                if explain:
                    explain_target(target, rule["require"], path, relations, rows)
                targets.append(target)
            if old:
                for key in sorted(old.keys() - found.keys()):
                    budget -= 1
                    require(budget >= 0, "POLICY_TARGET_LIMIT", "policy")
                    path = old[key]
                    ids = [prior.links[path[i], rel][path[i + 1]] for i, rel in enumerate(relations)]
                    target = dict(target=path[-1], status="unknown", reason="target-removed",
                                  evidence_ids=sorted(set(ids)))
                    if explain:
                        explain_target(target, rule["require"], path, relations, ())
                    targets.append(target)
            if targets:
                verdict = _quantify({t["status"] for t in targets}, mode)
                reason = "quantified"
            elif changed and prior and found:
                verdict, reason = "skipped", "no-changed-target"
            else:
                verdict = "unknown"
                reason = ("missing-subject" if subject not in bundle.models else
                          "missing-baseline-evidence" if changed and not prior else "missing-target")
            if verdict == "unknown" and (strict or rule.get("on_unknown") == "block"):
                verdict, reason = "blocked", "unknown-blocked" if targets else reason
            result = dict(rule=rule["id"], subject=subject, status=verdict, reason=reason,
                          quantifier=mode, targets=targets)
            if explain and not targets:
                explain_target(result, rule["require"], [subject], relations, ())
            if explain and mode == "none" and verdict == "blocked" and reason == "quantified":
                result["guidance"] = "Review the matching targets forbidden by the none quantifier."
            results.append(result)
    counts = Counter(row["status"] for row in results)
    return dict(evidence_id=bundle.identity, baseline=prior.identity if prior else None, results=results,
                counts=dict(counts), status="blocked" if counts["blocked"] else "unknown" if counts["unknown"] else "allowed")
