"""Rebuild normalized evidence from caller-owned inputs without rendering exports."""
from collections import Counter, defaultdict
import re

from ai_bom_generator import __version__
from ai_bom_generator.app import InputOptions, collection_config
from ai_bom_generator.bundle.graph import assemble, digest
from ai_bom_generator.bundle.store import load
from ai_bom_generator.collectors import collect_evidence
from ai_bom_generator.review.io import require
from ai_bom_generator.security import PathPolicy, Redactor


def _semantic_index(parts):
    """Retain multiplicity, typed values, ownership and origins, ignoring source coordinates."""
    groups = defaultdict(Counter)
    graph = parts["graph"]
    kinds = {"artifacts": "selection", "dependencies": "dependencies", "models": "metadata"}
    subjects = {}
    for section in ("subjects", "components"):
        for node in graph[section]:
            category = kinds.get(node["kind"], "references")
            subjects[node["id"]] = category
            groups[category][digest(node)] += 1
    for edge in graph["relationships"]:
        groups["relationships"][digest(edge)] += 1
    if "coverage" in graph:
        groups["coverage"][digest(graph["coverage"])] += 1
    for claim in parts["claims"]["claims"]:
        value = {k: v for k, v in claim.items() if k not in ("source", "evidence_id")}
        groups[subjects[claim["subject"]]][digest(value)] += 1
    for item in parts["observations"]["observations"]:
        category = {"artifact": "artifacts", "dependency": "dependencies"}.get(item["kind"], item["kind"])
        value = {k: v for k, v in item.items() if k not in ("source", "occurrence_id", "selected_by")}
        groups[category][digest(value)] += 1
    return groups


def recollect(root, options: InputOptions):
    require(options.config is not None, "CONFIG_REQUIRED", "config")
    prior, report = load(root)
    require(prior["graph"]["source"] == "collected", "COLLECTED_BUNDLE_REQUIRED", "graph")
    policy = PathPolicy(options.model_directory)
    require(not policy.is_inside_root(root.resolve()) and not policy.root.is_relative_to(root.resolve()),
            "OVERLAPPING_INPUTS", "input")
    config = collection_config(options, policy)
    redactor = Redactor("strict")
    evidence = collect_evidence(config, policy, redactor)
    current, _ = assemble(config, evidence, redactor)
    identity = digest(current)
    exact = report["evidence_id"] == identity
    changes = {}
    if not exact:
        before, after = _semantic_index(prior), _semantic_index(current)
        for key in sorted(before.keys() | after.keys()):
            if before[key] != after[key]:
                changes[key] = {"removed": (before[key] - after[key]).total(),
                                "added": (after[key] - before[key]).total()}
    producer = report["summary"]["tool"]
    recorded = producer if re.fullmatch(r"ai-bom-generator [0-9]+\.[0-9]+\.[0-9]+", producer) else None
    collector = f"ai-bom-generator {__version__}"
    return dict(status="blocked" if changes else "verified", evidence_id=report["evidence_id"],
                recollected_id=identity, identity_match=exact, semantic_match=not changes, changes=changes,
                collector=collector, recorded_generator=recorded, generator_matches=producer == collector,
                config_version=(config.graph or config.data)["schema_version"],
                artifacts_checked=len(evidence.artifacts))
