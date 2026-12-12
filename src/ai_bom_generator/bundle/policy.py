"""Evaluate versioned, bounded graph requirements against committed evidence."""
from collections import Counter
from pathlib import Path
import tomllib

from ai_bom_generator.bundle.policy_evidence import claim_status, explain_target
from ai_bom_generator.bundle.snapshot import VerifiedBundle
from ai_bom_generator.bundle.store import validate
from ai_bom_generator.review.io import ReviewError, require
from ai_bom_generator.security.file_io import open_binary_nofollow, snapshot_stat


def read_rules(path: Path) -> dict:
    limit = 1024 * 1024
    try:
        with open_binary_nofollow(path) as stream:
            initial = snapshot_stat(stream.fileno())
            raw = stream.read(limit + 1)
            require(len(raw) <= limit and initial == snapshot_stat(stream.fileno()), "INVALID_POLICY", "policy")
        data = tomllib.loads(raw.decode("utf-8"))
        if data.get("schema_version") == "2":
            validate(data, "policy-v2")
            require(len({r["id"] for r in data["rules"]}) == len(data["rules"]), "DUPLICATE_RULE", "policy")
            for rule in data["rules"]:
                if rule["require"].startswith("artifact."):
                    require(rule["path"][-1] == "contains", "INVALID_ARTIFACT_PATH", "policy")
        else:
            validate(data, "policy-v1")
    except (OSError, UnicodeError, tomllib.TOMLDecodeError, RecursionError) as exc:
        raise ReviewError("INVALID_POLICY", "policy") from exc
    return data


def evaluate(root: Path, path: Path, baseline: Path | None, strict: bool, *, explain=False) -> dict:
    rules = read_rules(path)
    current = VerifiedBundle.read(root)
    prior = VerifiedBundle.read(baseline) if baseline else None
    return evaluate_snapshot(current, rules, prior, strict, explain=explain)


def evaluate_snapshot(current: VerifiedBundle, policy, prior: VerifiedBundle | None, strict: bool, *, explain=False):
    rules = policy["rules"]
    if policy.get("schema_version") == "2":
        from ai_bom_generator.bundle.policy_v2 import evaluate_v2
        result = evaluate_v2(current, rules, prior, strict, explain)
    else:
        result = _direct(current, rules, prior, strict, explain)
    if explain or policy.get("schema_version") == "2":
        result["schema_version"] = "ai-bom-policy/v2"
    return result


def _direct(current, rules, prior, strict, explain):
    previous = prior.links if prior else {}
    models = current.models
    edges = current.links
    results = []
    for number, rule in enumerate(rules, 1):
        kind, field = rule["require"].split(".")
        relation = rule.get("relationship")
        origins = rule.get("origin", [])
        for subject in [rule["id"]] if "id" in rule else models:
            def record(target, status, reason, ids):
                item = dict(rule=number, subject=subject, target=target, status=status,
                            reason=reason, evidence_ids=sorted(set(ids)))
                if explain:
                    path = [subject, target] if target and target != subject else [subject]
                    sources = (current.artifacts.get((subject, target), ()) if kind == "artifact"
                               else current.claims.get((target, field), ()))
                    explain_target(item, rule["require"], path, [relation] if relation else [], sources)
                results.append(item)

            links = edges.get((subject, relation), {})
            if subject not in models:
                record(None, "unknown", "missing-subject", [])
            elif field == "unchanged":
                old = previous.get((subject, relation), {})
                proofs = [*links.values(), *old.values()]
                if not old:
                    record(None, "unknown", "missing-baseline-evidence", proofs)
                elif old.keys() != links.keys():
                    record(None, "blocked", "base-changed", proofs)
                else:
                    record(None, "allowed", "same-base", proofs)
            else:
                targets = [t for t in links if current.nodes[t]["kind"] == kind + "s"] if relation else [subject]
                if kind == "artifact" and (subject, subject) in current.artifacts:
                    targets.append(subject)
                if not targets:
                    record(None, "unknown", "missing-target", [])
                for target in sorted(targets):
                    ids = [links[target]] if target in links else []
                    if kind == "artifact":
                        observations = [r["occurrence_id"] for r in current.artifacts.get((subject, target), ())]
                        if observations:
                            record(target, "allowed", "observed", ids + observations)
                        else:
                            record(target, "unknown", "missing-observation", ids)
                    else:
                        rows = current.claims.get((target, field), ())
                        status, reason = claim_status(rows, origins)
                        record(target, status, reason, ids + [r["evidence_id"] for r in rows])
    counts = Counter(r["status"] for r in results)
    blocked = counts["blocked"] or (strict and counts["unknown"])
    return dict(evidence_id=current.identity, baseline=prior.identity if prior else None, results=results, counts=dict(counts),
                status="blocked" if blocked else "unknown" if counts["unknown"] else "allowed")
