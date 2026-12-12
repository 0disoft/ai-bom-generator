"""Shared evidence status and value-free explanation for both policy versions."""
from ai_bom_generator.security import Redactor


def claim_status(rows, origins):
    if any(row["status"] == "conflict" for row in rows):
        return "blocked", "conflict"
    available = {row["origin"] for row in rows if row["status"] == "reported"}
    if not available:
        return "unknown", "insufficient-evidence"
    if origins and available.isdisjoint(origins):
        return "blocked", "origin-mismatch"
    return "allowed", "reported"


def explain_target(row, requirement, path, relations, rows):
    field = requirement.split(".")[1]
    reason = row["reason"]
    guidance = {
        "conflict": "Reconcile conflicting declarations with the observed or parsed evidence.",
        "origin-mismatch": "Collect evidence from an accepted origin or review the rule's origin list.",
        "target-removed": "Check the previous path and restore the target or update the rule selector.",
        "missing-target": "Check the model relationships and target kinds in aibom.toml.",
        "missing-subject": "Check the model ID in aibom.toml and the policy selector.",
        "missing-baseline-evidence": "Supply a collected baseline with the same target and relationship path.",
        "missing-observation": "Check artifact ownership and include patterns in aibom.toml, then recollect.",
        "insufficient-evidence": f"Declare {field} on the target in aibom.toml or enable a supported collector.",
        "content-changed": "Review the selected artifact bytes against the baseline before approving this release.",
        "revision-changed": "Compare the target declaration with the baseline configuration.",
        "evidence-lost": "Restore the missing reported fields or their collection sources.",
        "base-changed": "Review derived-from links in aibom.toml against the baseline.",
    }
    sources = []
    for record in rows:
        source = {k: v for k, v in record.get("source", {}).items()
                  if k in ("path", "field", "collector") and isinstance(v, str)}
        sources.append(dict(source=source, origin=record.get("origin", "observed"),
                            status=record.get("status", "reported")))
    row.update(path=path, relationships=relations, requirement=requirement,
               sources=Redactor("strict").redact_json(sources), guidance=guidance.get(reason))
