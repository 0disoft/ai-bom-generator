"""Compose verified evidence for models sharing one relative artifact namespace."""
from pathlib import Path

from ai_bom_generator.bundle.graph import canonical, digest
from ai_bom_generator.bundle.namespace import Names, remap
from ai_bom_generator.bundle.plan import resolve
from ai_bom_generator.bundle.projection import remap_references, unbind
from ai_bom_generator.bundle.store import export_path, publish, verified_contents
from ai_bom_generator.review.io import require


def compose(inputs: list[Path], output: Path | None, links: list[str], *,
            sources=(), plan=None, replacements=(), dry_run=False, report=False, baseline=None) -> dict:
    bundles, relations, groups = resolve(inputs, sources, plan, replacements, links)
    require(2 <= len(bundles) <= 32, "EXPECTED_2_TO_32_BUNDLES", "compose")
    require(not baseline or dry_run, "BASELINE_REQUIRES_DRY_RUN", "compose")
    require(output or dry_run, "OUTPUT_REQUIRED", "compose")
    if output:
        require(not output.is_symlink() and not output.exists(), "FRESH_OUTPUT_REQUIRED", "output")
        require(all(not output.resolve().is_relative_to(item.path.resolve()) for item in bundles),
                "OVERLAPPING_OUTPUT", "output")
    names = Names(bool(sources or plan), groups)
    provenance = []
    nodes = {"subjects": [], "components": []}
    edges = []
    graph = {"schema_version": "1", "source": "collected", **nodes, "relationships": edges}
    exports, occurrences, warnings = {}, {}, {}
    claims, observations = [], []
    matched = set()
    context = []
    for index, item in enumerate(bundles):
        parts, verified, projections, mappings, rows = verified_contents(item.path)
        identity = verified["evidence_id"]
        require(item.pin is None or item.pin == identity, "SOURCE_PIN_MISMATCH", item.namespace)
        source = parts["graph"]
        require(source["source"] == "collected", "RECOLLECT_BASELINE", "graph")
        if index == 0 and "coverage" in source:
            graph["coverage"] = source["coverage"]
        require(graph.get("coverage") == source.get("coverage"), "INCOMPATIBLE_COVERAGE", "graph")
        mapping = names.register(item.namespace, parts, graph)
        provenance.append(dict(id=item.namespace, evidence_id=identity, nodes=mapping, replaced=item.replaced))
        if names.scoped:
            remap(parts, mapping, rows)
        require(len(nodes["subjects"]) <= 32, "SUBJECT_LIMIT", "graph")
        edges.extend(source["relationships"])
        claims.extend(parts["claims"]["claims"])
        records = parts["observations"]["observations"]
        shared = canonical(r for r in records if r["kind"] in ("git", "generation"))
        if index == 0:
            context = shared
            observations.extend(context)
        require(shared == context, "INCOMPATIBLE_CONTEXT", "observations")
        for row in records:
            if row["kind"] in ("git", "generation"):
                continue
            if row["kind"] == "dependency":
                # One physical lockfile record can be linked to several declarations.
                key = row["occurrence_id"]
                if key in occurrences:
                    prior = occurrences[key]
                    prior["references"] = sorted(set(prior["references"]) | set(row["references"]))
                    continue
                occurrences[key] = row
            observations.append(row)
        for key, payload in projections.items():
            unbind(payload, mappings[export_path(*key)])
            if names.scoped:
                remap_references(payload, mapping)
            exports[mapping[key[0]], key[1]] = payload
        for warning in rows:
            warning.pop("warning_id")
            warnings[digest(warning)] = warning
        matched.update(verified["summary"]["policy"]["matched"])

    added = canonical(names.resolve(relations))
    if groups:
        # Identical records may converge at explicitly shared components.
        edges[:] = {digest(edge): edge for edge in edges}.values()
        shared_claims = {c["evidence_id"]: c for c in claims if c["subject"] in names.shared}
        claims = [c for c in claims if c["subject"] not in names.shared]
        claims.extend(shared_claims.values())
    edges.extend(added)
    for section in ("subjects", "components", "relationships"):
        graph[section] = canonical(graph[section])
    parts = {"graph": graph, "claims": {"schema_version": "1", "claims": canonical(claims)},
             "observations": {"schema_version": "1", "observations": canonical(observations)}}
    warning_report = dict(schema_version="2", warning_count=len(warnings), warnings=canonical(warnings.values()))
    policy = dict(decision="blocked" if matched else "allowed", matched=sorted(matched))
    composition = dict(schema_version="ai-bom-composition/v1", sources=provenance, links=added,
                       shared=sorted(names.shared)) if dry_run or report else None
    result = publish(output, parts, exports, warning_report, policy, composition=composition, dry_run=dry_run)
    if baseline:
        from ai_bom_generator.bundle.detailed import detailed_snapshots
        from ai_bom_generator.bundle.snapshot import VerifiedBundle
        from ai_bom_generator.bundle.store import validate

        # Publication preflight has already checked schemas, bindings and artifact consistency.
        preview = VerifiedBundle.from_checked(parts, result["summary"])
        result["comparison"] = detailed_snapshots(VerifiedBundle.read(baseline), preview, ())
        validate(result, "composition-v1")
    return result
