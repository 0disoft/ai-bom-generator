"""Review a collected release and optional baseline in a single invocation."""
from ai_bom_generator.bundle.compare import compare_snapshots
from ai_bom_generator.bundle.detailed import detailed_snapshots
from ai_bom_generator.bundle.policy import evaluate_snapshot, read_rules
from ai_bom_generator.bundle.snapshot import VerifiedBundle
from ai_bom_generator.review.io import DETAIL_POLICIES, ReviewError, require


def _section(report, contract):
    return dict(report, schema_version="ai-bom-" + contract, exit_code=10 if report["status"] == "blocked" else 0)


def review(root, *, baseline=None, policy=None, detailed=False, strict=False, changes=(), model_directory=None,
           impact=False, explain=False, output=None, report_format=None, step_summary=None):
    require(baseline or not (detailed or changes), "BASELINE_REQUIRED", "input")
    require(detailed or not impact, "DETAILED_REQUIRED", "input")
    require(policy or not (strict or explain), "POLICY_REQUIRED", "input")
    require(detailed or not set(changes).intersection(DETAIL_POLICIES), "DETAILED_REQUIRED", "input")
    current = VerifiedBundle.read(root, model_directory)
    prior = None
    if baseline:
        try:
            prior = current if root == baseline else VerifiedBundle.read(baseline)
        except ReviewError as exc:
            raise ReviewError(exc.code, "baseline") from exc
    result = review_snapshots(current, prior, policy, detailed, strict, changes, impact, explain)
    if output or step_summary or report_format:
        from ai_bom_generator.reporting.release import write_reports
        write_reports(current, prior, result, output, report_format, step_summary,
                      protected=(root, baseline, model_directory))
    return result


def review_snapshots(current, prior, policy, detailed, strict, changes, impact, explain):
    decision = comparison = None
    if policy:
        try:
            rules = read_rules(policy)
        except ReviewError as exc:
            raise ReviewError(exc.code, "policy") from exc
        verdict = evaluate_snapshot(current, rules, prior, strict, explain=explain)
        decision = _section(verdict, "policy/v2" if "schema_version" in verdict else "policy/v1")
    if prior:
        if detailed:
            diff = detailed_snapshots(prior, current, changes, impact=impact)
            comparison = _section(diff, "diff-detailed/v2" if impact else "diff-detailed/v1")
        else:
            comparison = _section(compare_snapshots(prior, current, changes), "diff/v2")
    blocked = current.report["summary"]["exit_code"] or any(r and r["exit_code"] for r in (decision, comparison))
    result = dict(status="blocked" if blocked else "passed", verification=_section(current.report, "verify/v1"),
                policy=decision, comparison=comparison)
    if impact or (decision and decision["schema_version"] == "ai-bom-policy/v2"):
        result["schema_version"] = "ai-bom-review/v2"
    return result
