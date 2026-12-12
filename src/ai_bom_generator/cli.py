# llmnav/1 module
# id=aibom.cli.command
# role=Parse CLI commands including verify, attest, review, report and inspect, redact errors and return stable exit codes.
# owns=CLI arguments|error report routing|process exit codes
# excludes=BOM generation logic|exporter mapping
# search=ai-bom generate cli|command exit code|failure error report
# invariant=Expected failures retain stable exit codes and terminal error text is strictly redacted before display.
# stability=contract
# /llmnav
from __future__ import annotations

import argparse
import json
from itertools import groupby
from pathlib import Path
import sys
from typing import Never, TypedDict

from ai_bom_generator import __version__
from ai_bom_generator.app import DirectoryOptions, GenerateBomOptions, InputOptions, check_project, generate_bom
from ai_bom_generator.domain.warning import WARNING_CODES
from ai_bom_generator.errors import AIBomError, ExitCode, InvalidInputError
from ai_bom_generator.exporters.registry import EXPORTERS
from ai_bom_generator.onboarding import graph_starter, starter_config, write_starter_config
from ai_bom_generator.reporting import build_error_report, write_json_file
from ai_bom_generator.reporting.json_writer import write_json_stream
from ai_bom_generator.review.io import DETAIL_POLICIES, POLICIES, ReviewError
from ai_bom_generator.security import PathPolicy, Redactor


_TERMINAL_REDACTOR = Redactor("strict")


class InputArguments(TypedDict):
    model_directory: Path
    config: Path | None
    document_created: str | None
    discovery: bool | None
    max_artifact_matches: int | None
    max_artifact_bytes: int | None
    max_total_artifact_bytes: int | None
    max_scan_entries: int | None
    warnings: str | None
    fail_on: tuple[str, ...]


class AIBomArgumentParser(argparse.ArgumentParser):
    def error(self, message: str) -> Never:
        raise InvalidInputError(message, "input")


def _input_arguments(command: argparse.ArgumentParser, *, multiple: bool = False) -> None:
    command.add_argument("model_directory", type=Path, help="Local model project root.")
    command.add_argument("--config", type=Path, help="In-project config (default: <model_directory>/aibom.toml).")
    command.add_argument("--format", dest="output_format", metavar="FORMAT", action="append" if multiple else "store",
                         help=f"Override [output].format. Supported: {', '.join(EXPORTERS)}.")
    command.add_argument("--document-created", help="SPDX timestamp with timezone overriding [spdx].created.")
    policy = command.add_mutually_exclusive_group()
    policy.add_argument("--warnings", choices=["allow", "fail"], help="Override the config policy for all warnings.")
    policy.add_argument("--fail-on", action="append", choices=WARNING_CODES, metavar="CODE",
                        help="Fail only on these warning codes (repeatable). Overrides the config policy.")
    _selection_flags(command)


def _selection_flags(command):
    command.add_argument("--discover-artifacts", action=argparse.BooleanOptionalAction,
                         help="Enable or disable discovery of common model files.")
    for name, description in (
        ("max-artifact-matches", "Maximum candidates per pattern"),
        ("max-artifact-bytes", "Maximum bytes per file"),
        ("max-total-artifact-bytes", "Maximum total selected bytes"),
        ("max-scan-entries", "Maximum directory entries to visit"),
    ):
        command.add_argument(f"--{name}", type=int, metavar="N", help=description + " within the safety ceiling.")


def build_parser() -> argparse.ArgumentParser:
    parser = AIBomArgumentParser(
        prog="ai-bom", description="Prepare, inspect and generate a local AI bill of materials.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""Examples:
  ai-bom init ./model --output ./model/aibom.toml
  ai-bom check ./model --json
  ai-bom generate ./model --bundle ./release.aibom
  ai-bom lineage ./release.aibom --subject root
  ai-bom impact ./release.aibom --changed weights
  ai-bom review ./release.aibom --baseline ./previous.aibom --policy ./policy.toml --detailed --json
  ai-bom policy ./release.aibom --policy ./policy.toml
  ai-bom diff ./previous.aibom ./release.aibom --detailed
  ai-bom generate ./model --output bom.json --warning-report warnings.json""",
    )
    parser.add_argument("--version", action="version", version=f"ai-bom-generator {__version__}",
                        help="Print the installed version.")
    subparsers = parser.add_subparsers(dest="command", required=True, parser_class=AIBomArgumentParser)
    init = subparsers.add_parser("init", help="Print a starter aibom.toml or create a new file.")
    init.add_argument("--v2", action="store_true", help="Create a graph configuration for --bundle.")
    mode = init.add_mutually_exclusive_group()
    mode.add_argument("--model-id", help="Set the single model ID in a v2 starter.")
    mode.add_argument("--multi-model", action="store_true", help="Draft groups from local artifact names with --v2.")
    init.add_argument("model_directory", type=Path, help="Inspect common filenames at this project root.")
    init.add_argument("--output", type=Path, help="New config path, never overwritten (default: stdout).")

    check = subparsers.add_parser(
        "check", help="Check inputs and estimate hashing work without generating a BOM.",
        description="Validate inputs and estimate selected bytes without hashing artifacts or validating a BOM.",
        epilog="Example: ai-bom check ./model --fail-on MISSING_ARTIFACT --json",
    )
    _input_arguments(check)
    check.add_argument("--explain", action="store_true", help="Show per-model selection, overlaps and unlinked references.")
    check.add_argument("--json", action="store_true", help="Print a machine-readable preflight report.")
    generate = subparsers.add_parser(
        "generate", help="Generate an AI/ML BOM from a model directory.",
        epilog="Example: ai-bom generate ./model --output bom.json --warning-report warnings.json "
               "--fail-on DEPENDENCY_PARSE_FAILED",
    )
    _input_arguments(generate, multiple=True)
    generate.add_argument("--hash-workers", type=int, choices=range(1, 5), default=1,
                          help="Concurrent artifact hashes (default: 1).")
    generate.add_argument("--cache-dir", type=Path, help="Trusted local model export cache for bundle generation.")
    generate.add_argument("--refresh-cache", action="store_true", help="Rebuild all model exports in --cache-dir.")
    generate.add_argument("--bundle", type=Path, help="Portable evidence bundle directory for one or more formats.")
    generate.add_argument("--output-dir", type=Path,
                          help="Directory for multiple BOMs. Repeat --format for each distinct format.")
    generate.add_argument("--output", type=Path, help="BOM file outside the project.")
    generate.add_argument("--warning-report", type=Path, help="JSON warnings file.")
    generate.add_argument("--summary", help="Summary path or - for stdout (default).")
    generate.add_argument("--manifest", type=Path, help="Commit manifest path (default: beside summary or BOM).")
    generate.add_argument("--error-report", type=Path, help="Strictly redacted JSON on hard failure.")
    generate.add_argument("--redaction", choices=["strict", "off"], default="strict",
                          help="Redact sensitive output values (default: strict).")
    verify = subparsers.add_parser("verify", help="Verify a portable bundle or committed manifest and its files.")
    verify.add_argument("manifest", type=Path)
    verify.add_argument("--output-root", type=Path, help="Allowed report directory (default: manifest directory).")
    verify.add_argument("--model-directory", type=Path, help="Also rehash the listed model artifacts.")
    verify.add_argument("--json", action="store_true", help="Print the verification result as JSON.")
    mode = verify.add_mutually_exclusive_group()
    mode.add_argument("--recollect", action="store_true", help="Compare freshly collected local evidence.")
    mode.add_argument("--statement", type=Path, help="Check detached statement binding. Does not verify signatures.")
    verify.add_argument("--config", type=Path, help="Trusted project config required for --recollect.")
    _selection_flags(verify)
    attest = subparsers.add_parser("attest", help="Write an unsigned in-toto statement for a verified bundle.")
    attest.add_argument("bundle", type=Path)
    attest.add_argument("--output", type=Path, required=True, help="Fresh statement path outside the bundle.")
    compose = subparsers.add_parser("compose", help="Combine verified local bundles into a fresh bundle.")
    compose.add_argument("bundles", nargs="*", type=Path)
    compose.add_argument("--output", "--bundle", type=Path, help="Fresh output directory. Required unless previewing.")
    compose.add_argument("--source", action="append", default=[], metavar="ID=DIR", help="Namespace a bundle (repeat).")
    compose.add_argument("--plan", type=Path, help="Compose from a local TOML plan.")
    compose.add_argument("--replace", action="append", default=[], metavar="ID=DIR", help="Override a plan path, retaining its pin.")
    compose.add_argument("--baseline", type=Path, help="Compare the preview with a prior collected release.")
    compose.add_argument("--report", action="store_true", help="Include reports/composition.json outside the manifest.")
    compose.add_argument("--dry-run", action="store_true", help="Validate and print the proposed composition without writes.")
    compose.add_argument("--link", metavar="FROM:TYPE:TO", action="append", default=[],
                         help="Add a graph relationship between inputs. Repeat for multiple links.")
    diff = subparsers.add_parser("diff", help="Compare collected bundles or two same-format BOMs.")
    diff.add_argument("previous", type=Path)
    diff.add_argument("current", type=Path)
    diff.add_argument("--fail-on-change", choices=POLICIES + DETAIL_POLICIES, action="append", default=[],
                      help="Return 10 on matching changes. Repeat to select multiple policies.")
    diff.add_argument("--json", action="store_true", help="Print changes and counts as JSON.")
    diff.add_argument("--detailed", action="store_true", help="Explain collected evidence changes across bundles.")
    diff.add_argument("--impact", action="store_true", help="Trace detailed changes to affected models.")
    for name, option, help_text in (
        ("lineage", "--subject", "Follow outgoing relationships in a collected bundle."),
        ("impact", "--changed", "Find nodes that depend on a changed node."),
    ):
        query = subparsers.add_parser(name, help=help_text)
        query.add_argument("bundle", type=Path)
        query.add_argument(option, required=True, dest="start", metavar="ID")
        query.add_argument("--json", action="store_true")
    coverage = subparsers.add_parser("coverage", help="Explain field coverage in a verified collected bundle.")
    coverage.add_argument("bundle", type=Path)
    coverage.add_argument("--by-subject", action="store_true", help="Include model fields, evidence and guidance.")
    coverage.add_argument("--json", action="store_true")
    policy = subparsers.add_parser("policy", help="Evaluate evidence rules against a collected bundle.")
    policy.add_argument("bundle", type=Path)
    policy.add_argument("--policy", required=True, type=Path, help="Local TOML rule file.")
    policy.add_argument("--baseline", type=Path, help="Previous collected bundle for model.unchanged.")
    policy.add_argument("--fail-on-unknown", action="store_true", help="Block when evidence is insufficient.")
    policy.add_argument("--json", action="store_true")
    review = subparsers.add_parser("review", help="Verify a collected bundle and combine policy and comparison gates.")
    review.add_argument("bundle", type=Path)
    review.add_argument("--model-directory", type=Path, help="Rehash current artifacts.")
    review.add_argument("--policy", type=Path, help="Evaluate local TOML rules.")
    review.add_argument("--fail-on-unknown", action="store_true", help="Block unknown policy results.")
    review.add_argument("--baseline", type=Path, help="Compare with a previous collected bundle.")
    review.add_argument("--detailed", action="store_true", help="Explain changes against the baseline.")
    review.add_argument("--fail-on-change", choices=POLICIES + DETAIL_POLICIES, action="append", default=[])
    review.add_argument("--impact", action="store_true", help="Include model impact with detailed comparison.")
    for command in (policy, review):
        command.add_argument("--explain", action="store_true", help="Show rule paths, sources and remediation.")
    review.add_argument("--json", action="store_true")
    formats = ("html", "markdown", "junit")
    review.add_argument("--report-format", choices=formats, help="Also render this review to a local report.")
    review.add_argument("--report-output", type=Path, help="Fresh file for --report-format.")
    review.add_argument("--step-summary-output", type=Path, help="Fresh file for a bounded Markdown CI summary.")
    report = subparsers.add_parser("report", help="Render a verified release review offline.")
    report.add_argument("bundle", type=Path)
    report.add_argument("--format", choices=formats, default="html")
    report.add_argument("--output", type=Path, required=True, help="Fresh file outside the input bundles.")
    report.add_argument("--baseline", type=Path, help="Include detailed changes and model impact.")
    report.add_argument("--model-directory", type=Path, help="Rehash current artifacts.")
    report.add_argument("--policy", type=Path)
    report.add_argument("--fail-on-unknown", action="store_true")
    report.add_argument("--fail-on-change", choices=POLICIES + DETAIL_POLICIES, action="append", default=[])
    inspect = subparsers.add_parser("inspect", help="Compare exported fields with verified evidence.")
    inspect.add_argument("bundle", type=Path)
    inspect.add_argument("--mapping", action="store_true", required=True)
    inspect.add_argument("--json", action="store_true")
    migrate = subparsers.add_parser("migrate", help="Convert v0 configs or output sets, or inspect a bundle.")
    migrations = migrate.add_subparsers(dest="kind", required=True)
    for kind in ("config", "bundle", "inspect"):
        sub = migrations.add_parser(kind)
        sub.add_argument("source", type=Path)
        if kind != "inspect":
            sub.add_argument("--output", required=True, type=Path)
        if kind == "bundle":
            sub.add_argument("--output-root", type=Path)
    completion = subparsers.add_parser("completion", help="Print a shell completion registration.")
    completion.add_argument("shell", choices=["bash", "powershell"], help="Target shell.")
    return parser


def _print_check(report: dict) -> None:
    print(f"Configuration       {report['config'] or 'inline defaults'}")
    print(f"Format              {report['format']}")
    print(f"Model artifacts     {report['artifact_count']}")
    print(f"Estimated hash size {report['estimated_hash_bytes']:,} bytes")
    print(f"Dependencies        {report['dependency_file_count']} files, {report['dependency_package_count']} packages")
    print("References          " + ", ".join(f"{k}={v}" for k, v in report["reference_counts"].items()))
    if detail := report.get("explanation"):
        for model in detail["models"]:
            print(f"  {model['id']}  {model['artifact_count']} artifacts, {model['estimated_hash_bytes']:,} bytes")
        print("Unlinked references " + (", ".join(detail["unlinked_references"]) or "none"))
        print(f"Overlapping paths   {len(detail['overlapping_patterns'])}")
        for item in detail["overlapping_patterns"]:
            matches = ", ".join(f"{m['group']} {json.dumps(m['pattern'])}" for m in item["matches"])
            print(f"  {json.dumps(item['path'])}  {matches}")
    print(f"Warnings            {report['warning_count']}")
    for code, items in groupby(report["warnings"], key=lambda item: item["code"]):
        print(f"  {code} ({report['warnings_by_code'][code]})")
        for item in items:
            print(f"    {item['message']} {item.get('remediation', '')}".rstrip())
    print(f"Result              {report['status']}")
    print("Preflight only. Artifact hashing and BOM validation were skipped.")


def _print_coverage(report):
    def metrics(row):
        rate = row["completion_percent"]
        prefix = f"{rate:g}%" if rate is not None else "no profile"
        return f"{prefix}  satisfied={row['satisfied']} unknown={row['unknown']} conflicted={row['conflicted']}"

    print("Field coverage", report["profile"] or "not-assessed", metrics(report))
    if report["incomplete_shards"]:
        print("Incomplete shard sets:", ", ".join(report["incomplete_shards"]))
    for subject in report["subjects"]:
        print(subject["id"], metrics(subject), "shards=" + (subject["shard_status"] or "not-assessed"))
        for item in subject["fields"]:
            print(" ", json.dumps(item["field"]), item["status"], item["guidance"] or "")
            for proof in item["evidence"]:
                print("   ", proof["origin"], json.dumps(proof["source"]), proof["evidence_id"])


def _print_policy(report):
    for row in report["results"]:
        print(row["rule"], row["subject"], row.get("target") or "-", row["status"], row["reason"])
        for item in row.get("targets", []):
            print(" ", item["target"], item["status"], item["reason"])
        for detail in [row, *row.get("targets", [])]:
            if "path" in detail:
                print(" ", detail["requirement"], " -> ".join(detail["path"]), json.dumps(detail["relationships"]))
                for source in detail["sources"]:
                    print(" ", json.dumps(source, sort_keys=True))
            if detail.get("guidance"):
                print(" ", detail["guidance"])


def _print_impact(report):
    print("Affected models", report["impact"]["model_count"])
    for model in report["impact"]["models"]:
        for path in model["paths"]:
            print(path["snapshot"], path["scope"], " -> ".join(path["path"]), path["change_indexes"])


def _review(args) -> int:
    from ai_bom_generator.review.diff import compare
    from ai_bom_generator.review.verify import verify

    report: dict
    contract = "diff-detailed" if args.command == "diff" and args.detailed else args.command
    version = "v1"
    try:
        if args.command == "verify":
            if args.recollect:
                contract = "recollect"
            elif args.statement is not None:
                contract = "statement-check"
            if not args.recollect and any(x is not None for x in (
                args.config, args.discover_artifacts, args.max_artifact_matches, args.max_artifact_bytes,
                args.max_total_artifact_bytes, args.max_scan_entries,
            )):
                raise ReviewError("RECOLLECT_REQUIRED", "input")
            if contract != "verify" and (args.output_root is not None or not args.manifest.is_dir()):
                raise ReviewError("BUNDLE_DIRECTORY_REQUIRED", "manifest")
        if args.command == "diff" and args.impact and not args.detailed:
            raise ReviewError("DETAILED_REQUIRED", "input")
        if args.command == "inspect":
            from ai_bom_generator.bundle.mapping import inspect_mapping
            contract = "mapping"
            report = inspect_mapping(args.bundle)
        elif args.command == "review":
            from ai_bom_generator.bundle.review import review
            report = review(args.bundle, baseline=args.baseline, policy=args.policy, detailed=args.detailed,
                            strict=args.fail_on_unknown, changes=args.fail_on_change, model_directory=args.model_directory,
                            impact=args.impact, explain=args.explain, output=args.report_output,
                            report_format=args.report_format, step_summary=args.step_summary_output)
        elif args.command == "coverage":
            from ai_bom_generator.bundle.coverage import report_coverage
            report = report_coverage(args.bundle, args.by_subject)
        elif args.command in ("lineage", "impact"):
            from ai_bom_generator.bundle.lineage import trace
            report = trace(args.bundle, args.start, reverse=args.command == "impact")
        elif args.command == "policy":
            from ai_bom_generator.bundle.policy import evaluate
            report = evaluate(args.bundle, args.policy, args.baseline, args.fail_on_unknown, explain=args.explain)
        elif contract == "diff-detailed":
            from ai_bom_generator.bundle.detailed import detailed_diff
            if args.impact:
                version = "v2"
            report = detailed_diff(args.previous, args.current, args.fail_on_change, impact=args.impact)
        elif args.command == "diff" and set(args.fail_on_change).intersection(DETAIL_POLICIES):
            raise ReviewError("DETAILED_REQUIRED", "input")
        elif contract == "recollect":
            from ai_bom_generator.bundle.recollect import recollect
            if args.model_directory is None:
                raise ReviewError("MODEL_DIRECTORY_REQUIRED", "input")
            report = recollect(args.manifest, InputOptions(
                model_directory=args.model_directory, config=args.config, discovery=args.discover_artifacts,
                max_artifact_matches=args.max_artifact_matches, max_artifact_bytes=args.max_artifact_bytes,
                max_total_artifact_bytes=args.max_total_artifact_bytes, max_scan_entries=args.max_scan_entries))
        elif contract == "statement-check":
            from ai_bom_generator.bundle.attestation import verify_statement
            report = verify_statement(args.manifest, args.statement, args.model_directory)
        elif args.command == "verify" and args.manifest.is_dir():
            from ai_bom_generator.bundle.store import load
            if args.output_root is not None:
                raise ReviewError("BUNDLE_ROOT_FIXED", "manifest")
            _, report = load(args.manifest, args.model_directory)
        elif args.command == "diff" and (args.previous.is_dir() or args.current.is_dir()):
            from ai_bom_generator.bundle.compare import compare_bundles
            version = "v2"
            report = compare_bundles(args.previous, args.current, args.fail_on_change)
        elif args.command == "verify":
            report = verify(args.manifest, args.output_root, args.model_directory)
        else:
            report = compare(args.previous, args.current, args.fail_on_change)
        code = 10 if report["status"] == "blocked" else 0
    except AIBomError as exc:
        report = {"status": "failed", "error": "COLLECTION_FAILED" if exc.exit_code == 30 else "INVALID_INPUT",
                  "role": exc.stage}
        code = exc.exit_code
    except ReviewError as exc:
        report = {"status": "failed", "error": exc.code, "role": exc.role}
        code = 20
    except (OSError, ValueError, RuntimeError):
        report = {"status": "failed", "error": "INVALID_INPUT", "role": "input"}
        code = 20
    report.setdefault("schema_version", f"ai-bom-{contract}/{version}")
    report["exit_code"] = code
    if args.json:
        write_json_stream(sys.stdout, report)
    elif report["status"] == "failed":
        print(f'{report["error"]} ({report["role"]})', file=sys.stderr)
    elif args.command == "inspect":
        from ai_bom_generator.bundle.mapping import print_mapping
        print_mapping(report)
    elif args.command == "review":
        verified = report["verification"]
        print("Verified", verified["evidence_id"], "Generation policy", verified["summary"]["policy"]["decision"])
        for section in ("policy", "comparison"):
            if result := report[section]:
                print(section.capitalize(), result["status"], json.dumps(result["counts"], sort_keys=True))
        if args.explain:
            _print_policy(report["policy"])
        if args.impact:
            _print_impact(report["comparison"])
        print(report["status"].upper())
    elif args.command == "coverage":
        _print_coverage(report)
    elif contract == "recollect":
        print(report["status"].upper(), "Evidence ID match", report["identity_match"],
              "Semantic match", report["semantic_match"], "Generator match", report["generator_matches"])
        if not report["generator_matches"]:
            print("Recorded generator", report["recorded_generator"] or "unknown", "Current", report["collector"])
        for group, counts in report["changes"].items():
            print(group, "removed", counts["removed"], "added", counts["added"])
    elif contract == "statement-check":
        print("Statement matches manifest", report["manifest_sha256"], "Signature not checked.")
    elif args.command == "verify":
        print(f'Verified {report["files"]} files. Rehashed {report["artifacts_checked"]} artifacts.')
    elif args.command in ("lineage", "impact"):
        print(args.command.upper(), report["root"]["id"])
        for node in report["nodes"]:
            print(node["scope"], " -> ".join(node["path"]))
        if report["unlinked_components"]:
            print("Unlinked", ", ".join(report["unlinked_components"]))
    elif args.command == "policy":
        _print_policy(report)
        print(report["status"].upper())
    else:
        for change in report["changes"]:
            if contract == "diff-detailed":
                print(json.dumps(change, sort_keys=True))
                continue
            name = json.dumps(change["name"], ensure_ascii=False)
            line = f'{change["change"].upper():8} {change["category"]} {name}'
            if change["change"] == "updated":
                line += " " + json.dumps(change["before"]) + " -> " + json.dumps(change["after"])
            print(line)
        if args.impact:
            _print_impact(report)
        print(report["status"].upper(), ", ".join(f"{n} {k}" for k, n in report["counts"].items()))
    return code


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    effective_argv = list(sys.argv[1:] if argv is None else argv)
    error_report_path: Path | None = None
    check_json = effective_argv[:1] == ["check"] and "--json" in effective_argv
    try:
        args = parser.parse_args(effective_argv)
        if args.command in ("verify", "diff", "lineage", "impact", "policy", "coverage", "review", "inspect"):
            return _review(args)
        if args.command == "attest":
            from ai_bom_generator.bundle.attestation import attest
            attest(args.bundle, args.output)
            print("Unsigned statement written. Sign and verify externally.")
            return 0
        if args.command == "report":
            from ai_bom_generator.bundle.review import review
            result = review(args.bundle, baseline=args.baseline, policy=args.policy, strict=args.fail_on_unknown,
                            detailed=bool(args.baseline), impact=bool(args.baseline), explain=bool(args.policy),
                            changes=args.fail_on_change, model_directory=args.model_directory,
                            output=args.output, report_format=args.format)
            print(result["status"].upper(), args.format, "report written.")
            return 10 if result["status"] == "blocked" else 0
        if args.command == "compose":
            from ai_bom_generator.bundle.compose import compose
            try:
                summary = compose(args.bundles, args.output, args.link, sources=args.source, plan=args.plan,
                                  replacements=args.replace, dry_run=args.dry_run, report=args.report,
                                  baseline=args.baseline)
            except (OSError, RuntimeError) as exc:
                raise ReviewError("COMPOSITION_IO_ERROR", "compose") from exc
            write_json_stream(sys.stdout, summary)
            return summary["exit_code"]
        if args.command == "migrate":
            from ai_bom_generator.bundle.migration import migrate
            write_json_stream(sys.stdout, migrate(args))
            return 0
        if args.command == "completion":
            from ai_bom_generator.completion import render_completion

            print(render_completion(parser, args.shell), end="")
            return ExitCode.SUCCESS
        if args.command == "init":
            policy = PathPolicy(args.model_directory)
            if not args.v2 and (args.multi_model or args.model_id is not None):
                parser.error("--model-id and --multi-model require --v2.")
            text = graph_starter(policy, args.model_id, args.multi_model) if args.v2 else starter_config(policy)
            if args.output is None or args.output == Path("-"):
                sys.stdout.write(text)
            else:
                write_starter_config(policy, args.output, text)
            return ExitCode.SUCCESS

        inputs = InputArguments(
            model_directory=args.model_directory,
            config=args.config,
            document_created=args.document_created,
            discovery=args.discover_artifacts,
            max_artifact_matches=args.max_artifact_matches,
            max_artifact_bytes=args.max_artifact_bytes,
            max_total_artifact_bytes=args.max_total_artifact_bytes,
            max_scan_entries=args.max_scan_entries,
            warnings=args.warnings,
            fail_on=tuple(args.fail_on or ()),
        )
        if args.command == "check":
            report = check_project(InputOptions(**inputs, output_format=args.output_format), explain=args.explain)
            if args.json:
                write_json_stream(sys.stdout, report)
            else:
                _print_check(report)
            code = report["exit_code"]
            if not isinstance(code, int):
                raise RuntimeError("Invalid preflight result")
            return code

        if args.refresh_cache and args.cache_dir is None:
            parser.error("--refresh-cache requires --cache-dir.")
        if args.cache_dir is not None and args.bundle is None:
            parser.error("--cache-dir requires --bundle.")
        formats = tuple(args.output_format or ())
        if args.bundle is not None:
            from ai_bom_generator.app import generate_bundle
            if any(v is not None for v in (args.output_dir, args.output, args.summary, args.warning_report, args.manifest)):
                parser.error("--bundle cannot be combined with legacy output paths.")
            cache = None
            if args.cache_dir is not None:
                from ai_bom_generator.bundle.cache import ProjectionCache
                if args.redaction != "strict":
                    parser.error("--cache-dir requires strict redaction.")
                cache = ProjectionCache(args.cache_dir, args.model_directory, args.bundle, args.refresh_cache)
            if args.error_report is not None:
                path = PathPolicy(args.model_directory).validate_output_file(args.error_report, "Error report")
                if cache and path.is_relative_to(cache.root):
                    parser.error("--error-report must be outside the cache.")
                if path.is_relative_to(args.bundle.resolve()) or args.bundle.resolve().is_relative_to(path):
                    parser.error("--error-report must be separate from the bundle.")
                error_report_path = path
                _remove_stale_error_report(path)
            summary = generate_bundle(InputOptions(**inputs), args.bundle, formats, args.redaction, args.hash_workers, cache=cache)
            if cache is not None:
                print(f"Model exports reused={cache.hits} built={cache.misses} cache_write_errors={cache.write_errors}",
                      file=sys.stderr)
            write_json_stream(sys.stdout, summary)
            return summary["exit_code"]
        if args.output_dir is not None:
            if any(value is not None for value in (args.output, args.warning_report, args.summary, args.manifest)):
                parser.error("--output-dir cannot be combined with individual output paths.")
            options = DirectoryOptions(**inputs, formats=formats, output_dir=args.output_dir, redaction=args.redaction, hash_workers=args.hash_workers)
            if args.error_report is not None:
                error_report_path = options.destinations(PathPolicy(args.model_directory), args.error_report)["error_report"]
        else:
            if len(formats) > 1:
                parser.error("Repeated --format requires --output-dir.")
            summary_path = None if args.summary in (None, "-") else Path(args.summary)
            manifest_path = args.manifest
            if manifest_path is None and args.output is not None:
                manifest_path = _default_manifest_path(args.output, summary_path)
            if args.error_report is not None:
                error_report_path = PathPolicy(args.model_directory).validate_outputs(
                    bom=args.output, warning_report=args.warning_report, summary=summary_path,
                    manifest=manifest_path, error_report=args.error_report,
                )["error_report"]
            if args.output is None or args.warning_report is None:
                parser.error("Single-format generation requires --output and --warning-report.")
            options = GenerateBomOptions(
                **inputs, output_format=formats[0] if formats else None,
                output=args.output, warning_report=args.warning_report,
                summary=summary_path, manifest=manifest_path,
                summary_stdout=summary_path is None, redaction=args.redaction, hash_workers=args.hash_workers,
            )
        _remove_stale_error_report(error_report_path)
        return generate_bom(options)
    except SystemExit as exc:
        if exc.code in (0, None):
            return ExitCode.SUCCESS
        raise
    except ReviewError as exc:
        print(f"ai-bom: {exc.code} ({exc.role})", file=sys.stderr)
        _write_failure_report(error_report_path, InvalidInputError(exc.code, "input"))
        return 20
    except AIBomError as exc:
        print(f"ai-bom: {exc.stage}: {_TERMINAL_REDACTOR.redact_text(exc.message)}", file=sys.stderr)
        if check_json:
            write_json_stream(sys.stdout, build_error_report(exc, _TERMINAL_REDACTOR))
        elif effective_argv[:1] in (["diff"], ["verify"], ["policy"], ["lineage"], ["impact"], ["coverage"], ["review"], ["inspect"]) and "--json" in effective_argv:
            contract = "diff-detailed" if effective_argv[0] == "diff" and "--detailed" in effective_argv else effective_argv[0]
            if contract == "verify" and "--recollect" in effective_argv:
                contract = "recollect"
            elif contract == "verify" and "--statement" in effective_argv:
                contract = "statement-check"
            if contract == "inspect":
                contract = "mapping"
            write_json_stream(sys.stdout, {"schema_version": f"ai-bom-{contract}/v1",
                                           "status": "failed", "exit_code": exc.exit_code,
                                           "error": "INVALID_ARGUMENT", "role": "input"})
        _write_failure_report(error_report_path, exc)
        return exc.exit_code
    except Exception as exc:
        print(f"ai-bom: internal-error: {_TERMINAL_REDACTOR.redact_text(str(exc))}", file=sys.stderr)
        if check_json:
            write_json_stream(sys.stdout, build_error_report(exc, _TERMINAL_REDACTOR))
        _write_failure_report(error_report_path, exc)
        return ExitCode.INTERNAL_ERROR


def _default_manifest_path(output: Path, summary: Path | None) -> Path:
    base = summary if summary is not None else output
    return base.with_name(f"{base.name}.manifest.json")


def _remove_stale_error_report(path: Path | None) -> None:
    if path is None:
        return
    try:
        path.unlink(missing_ok=True)
    except OSError as exc:
        raise InvalidInputError(f"Could not remove stale error report: {path}: {exc}", "output") from exc


def _write_failure_report(path: Path | None, error: AIBomError | Exception) -> None:
    if path is None:
        return
    try:
        write_json_file(path, build_error_report(error, _TERMINAL_REDACTOR))
    except Exception as exc:
        message = _TERMINAL_REDACTOR.redact_text(str(exc))
        print(f"ai-bom: error-report: could not write {path}: {message}", file=sys.stderr)
