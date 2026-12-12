"""Value-free presentation of a single release review. No additional bundle reads."""
from collections import Counter
from dataclasses import dataclass
import xml.etree.ElementTree as ET

from ai_bom_generator.bundle.coverage import snapshot_coverage
from ai_bom_generator.bundle.detailed import detailed_snapshots
from ai_bom_generator.reporting.publish import publish_files
from ai_bom_generator.review.io import require
from ai_bom_generator.security import Redactor


@dataclass
class Table:
    title: str
    columns: tuple[str, ...]
    rows: list[tuple]
    empty: str = "None recorded."


def _source(source):
    return " · ".join(source[k] for k in ("path", "field", "collector") if isinstance(source.get(k), str))


def _rules(policy):
    for row in policy["results"]:
        for item in row.get("targets") or [row]:
            yield (row["rule"], row["subject"], row["status"], item.get("target") or "—",
                   item["status"], item["reason"], item.get("guidance") or row.get("guidance") or "—",
                   " · ".join(item.get("evidence_ids", ())))


def _changes(diff):
    for index, change in enumerate(diff["changes"]):
        name = change["name"]
        if change.get("owner"):
            name = change["owner"] + " / " + name
        detail = change.get("path") or change.get("operation") or ""
        if change["change"] == "moved" or change["category"] == "dependency":
            detail = f'{change.get("before") or "—"} → {change.get("after") or "—"}'
        yield (index + 1, change["category"], name, change["change"], detail)


def _tables(bundle, coverage, policy, diff, short):
    models, gaps, paths = [], [], []
    impact = {m["id"]: m for m in diff["impact"]["models"]} if diff else {}
    subjects = {s["id"]: s for s in coverage["subjects"]}
    for key in sorted(subjects.keys() | impact.keys()):
        info = subjects.get(key)
        pct = info["completion_percent"] if info else None
        ratio = f'{info["satisfied"]}/{info["required"]} · {pct:g}%' if info and pct is not None else "Not assessed"
        affected = impact.get(key, {})
        indexes = set()
        for path in affected.get("paths", []):
            indexes.update(path["change_indexes"])
            if short:
                continue
            paths.append((key, path["snapshot"], path["scope"], " → ".join(path["path"]),
                          " · ".join(path["relationships"]), ", ".join(str(i + 1) for i in path["change_indexes"])))
        categories = Counter(diff["changes"][i]["category"] for i in indexes)
        breakdown = ", ".join(f"{count} {category}" for category, count in sorted(categories.items()))
        models.append((key, ratio if info else "Removed", (info or {}).get("shard_status") or "—",
                       affected.get("scope", "None" if diff else "—"), breakdown or ("0" if diff else "—")))
        for field in (info or {}).get("fields", []):
            if field["status"] != "satisfied":
                gaps.append((key, field["field"], field["status"], field["guidance"]))
    yield Table("Models", ("Model", "Field coverage", "Shards", "Impact", "Changes"), models)
    yield Table("Policy", ("Rule", "Model", "Decision", "Target", "Finding", "Reason", "Guidance", "Evidence"),
                list(_rules(policy)) if policy else [], "No evidence policy supplied.")
    yield Table("Evidence gaps", ("Model", "Field", "State", "Guidance"), gaps,
                "No field gaps." if coverage["profile"] else "No required-field profile configured.")
    if short:
        return
    edges = [(s, rel, t, bundle.nodes[t]["kind"]) for s, rel, t in bundle.edges]
    yield Table("Relationships", ("From", "Relationship", "To", "Kind"), edges)
    yield Table("Impact paths", ("Model", "Snapshot", "Scope", "Path", "Relationships", "Changes"), paths,
                "No affected models." if diff else "Supply a baseline to trace impact.")
    yield Table("Changes", ("#", "Category", "Object", "Change", "Detail"),
                list(_changes(diff)) if diff else [], "No changes." if diff else "No baseline supplied.")
    evidence = [(r["subject"], r["field"], r["origin"], r["status"], _source(r["source"]), r["evidence_id"])
                for r in bundle.parts["claims"]["claims"]]
    for kind in ("artifact", "dependency"):
        for r in bundle.observations.get(kind, ()):
            evidence.append((r["owner"] if kind == "artifact" else ", ".join(r["references"]),
                             r["path"] if kind == "artifact" else r["name"], kind, "observed",
                             _source(r["source"]), r["occurrence_id"]))
    yield Table("Evidence", ("Node", "Field or item", "Origin", "Status", "Source", "Evidence ID"), evidence)


def _safe(value):
    return "".join(c if c.isprintable() else " " for c in str(value))


def _cell(value, short):
    text = _safe(value)
    if short and len(text) > 120:
        text = text[:117] + "..."
    return "`" + (text.replace("`", "ʼ").replace("|", "\\|").replace("@", "＠") or "—") + "`"


def markdown(data, short=False):
    lines = [f"## AI-BOM release · {data['status']}", "", f"Evidence `{data['identity']}`", "",
             data["gates"], "", f"Affected models: {data['affected']}", ""]
    for table in data["tables"]:
        rows = table.rows
        if short:
            if table.title == "Policy":
                rows = [r[:6] for r in rows if r[2] in ("blocked", "unknown") or r[4] == "unknown"]
            elif table.title not in ("Models", "Evidence gaps"):
                continue
            if not rows:
                continue
        lines.extend([f"### {table.title}", ""])
        if not rows:
            lines.extend([table.empty, ""])
            continue
        cols = table.columns[:len(rows[0])]
        lines.extend([" | ".join(cols), " | ".join("---" for _ in cols)])
        for row in rows[:50] if short else rows:
            lines.append(" | ".join(_cell(v, short) for v in row))
        if short and len(rows) > 50:
            lines.append(f"\n{len(rows) - 50} more rows in the full report.")
        lines.append("")
    return "\n".join(lines) + "\n"


def junit(result):
    suite = ET.Element("testsuite", name="AI-BOM release")
    counts = Counter()

    def case(name, status, message):
        node = ET.SubElement(suite, "testcase", classname="ai-bom", name=_safe(name))
        if status == "blocked":
            ET.SubElement(node, "failure", message=_safe(message))
            counts["failures"] += 1
        if status in ("skipped", "unknown"):
            ET.SubElement(node, "skipped", message=_safe(message))
            counts["skipped"] += 1

    generation = result["verification"]["summary"]["policy"]
    case("generation", generation["decision"], ", ".join(generation["matched"]))
    if diff := result["comparison"]:
        case("comparison", diff["status"], str(diff["counts"]))
    if decision := result["policy"]:
        case("policy", decision["status"], str(decision["counts"]))
        for row in decision["results"]:
            reasons = sorted({r["reason"] for r in row.get("targets", []) if r["status"] != "allowed"})
            case(f'{row["rule"]} / {row["subject"]} / {row.get("target") or "group"}',
                 row["status"], ", ".join([row["reason"], *reasons]))
    suite.attrib.update(tests=str(len(suite)), failures=str(counts["failures"]), skipped=str(counts["skipped"]), errors="0")
    return ET.tostring(suite, encoding="unicode", xml_declaration=True) + "\n"


def write_reports(bundle, prior, result, output, fmt, step_summary, *, protected):
    require(bool(output) == bool(fmt), "REPORT_FORMAT_AND_OUTPUT_REQUIRED", "output")
    files = []
    if fmt == "junit":
        files.append((output, junit(result)))
    if fmt in ("markdown", "html") or step_summary:
        diff, policy = result["comparison"], result["policy"]
        details = diff
        if prior and not (diff and "impact" in diff):
            details = detailed_snapshots(prior, bundle, (), impact=True)
        coverage = snapshot_coverage(bundle)
        tables = []
        redactor = Redactor("strict")
        for table in _tables(bundle, coverage, policy, details, fmt not in ("markdown", "html")):
            table.rows = [tuple(_safe(redactor.redact_text(str(v))) for v in row) for row in table.rows]
            tables.append(table)
        summary = bundle.report["summary"]
        gates = (f'Generation {summary["policy"]["decision"]} · Policy {policy["status"] if policy else "not evaluated"}'
                 f' · Comparison {diff["status"] if diff else "not evaluated"} · {summary["warning_count"]} warnings')
        if matched := summary["policy"]["matched"]:
            gates += " · Blocked warnings " + ", ".join(matched)
        data = dict(status=result["status"], identity=bundle.identity, gates=gates, tables=tables,
                    models=len(bundle.models), components=len(bundle.graph["components"]), artifacts=summary["artifact_count"],
                    baseline=prior.identity if prior else None,
                    affected=details["impact"]["model_count"] if details else "Not assessed")
        if step_summary:
            files.append((step_summary, markdown(data, short=True)))
        if fmt == "html":
            from ai_bom_generator.reporting.html_report import render
            files.append((output, render(data)))
        elif fmt == "markdown":
            files.append((output, markdown(data)))
    publish_files(files, protected)
