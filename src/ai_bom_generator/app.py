# llmnav/1 module
# id=aibom.app.generation
# role=Prepare local preflight and generation runs, enforce warning policy, and publish validated output sets.
# owns=preflight and generation|exporter selection|warning policy|output set validation
# excludes=CLI argument parsing|evidence collector internals
# search=generate ai bom|select bom exporter|write generation outputs
# invariant=Generated BOM, warning, summary, and manifest destinations are distinct, non-overlapping, and outside the target model directory.
# stability=architecture
# /llmnav
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from pathlib import Path
import time

from ai_bom_generator.collectors import collect_evidence
from ai_bom_generator.collectors.pipeline import check_inputs
from ai_bom_generator.config import LoadedConfig, load_config
from ai_bom_generator.config.artifact_options import apply_artifact_overrides
from ai_bom_generator.domain.warning import WARNING_CODES, Warning
from ai_bom_generator.errors import ExitCode, InvalidInputError
from ai_bom_generator.exporters.registry import DEFAULT_FORMAT, Exporter, export_format, prepare_exporter, prepare_exports
from ai_bom_generator.reporting import build_summary, build_warning_report, write_json_output_set
from ai_bom_generator.reporting.json_writer import write_json_stream
from ai_bom_generator.security import PathPolicy, Redactor


@dataclass(frozen=True, kw_only=True)
class InputOptions:
    model_directory: Path
    config: Path | None = None
    output_format: str | None = None
    warnings: str | None = None
    fail_on: tuple[str, ...] = ()
    discovery: bool | None = None
    max_artifact_matches: int | None = None
    max_artifact_bytes: int | None = None
    max_total_artifact_bytes: int | None = None
    max_scan_entries: int | None = None
    document_created: str | None = None


@dataclass(frozen=True)
class GenerateBomOptions(InputOptions):
    output: Path
    warning_report: Path
    summary: Path | None
    manifest: Path
    summary_stdout: bool
    redaction: str
    hash_workers: int = 1


@dataclass(frozen=True)
class DirectoryOptions(InputOptions):
    formats: tuple[str, ...]
    output_dir: Path
    redaction: str
    hash_workers: int = 1

    def destinations(self, policy: PathPolicy, error_report: Path | None = None) -> dict[str, Path]:
        if len(self.formats) < 2 or len(set(self.formats)) != len(self.formats):
            raise InvalidInputError("--output-dir requires at least two distinct --format values without duplicates.", "input")
        if self.output_dir.is_symlink():
            raise InvalidInputError("Output directory must not be a symlink.", "input")
        root = self.output_dir
        return policy.validate_outputs(
            bom=None,
            additional_boms={name: root / export_format(name).filename for name in self.formats},
            warning_report=root / "warnings.json", summary=root / "summary.json",
            manifest=root / "manifest.json", error_report=error_report,
        )


@dataclass(frozen=True)
class PreparedRun:
    config: LoadedConfig
    exporters: dict[str, Exporter]
    fail_all: bool
    fail_on: frozenset[str]

    def fails(self, warnings: tuple[Warning, ...]) -> bool:
        return any(self.fail_all or warning.code in self.fail_on for warning in warnings)


def collection_config(options: InputOptions, policy: PathPolicy) -> LoadedConfig:
    config = load_config(options.config, policy)
    config = apply_artifact_overrides(config, options.discovery, {
        "matches_per_pattern": options.max_artifact_matches,
        "single_file_bytes": options.max_artifact_bytes,
        "total_bytes": options.max_total_artifact_bytes,
        "visited_entries": options.max_scan_entries,
    })
    if config.graph and len(config.graph["models"]) > 1:
        if config.get_table("artifacts").get("discovery"):
            raise InvalidInputError("Use explicit owners instead of discovery for multiple models.", "config")
        for model in config.graph["models"]:
            if "model_card" in model:
                policy.resolve_existing_file(model["model_card"], required=True)
    return config


def _prepare(options: InputOptions, policy: PathPolicy, bundle_formats: tuple[str, ...] | None = None) -> PreparedRun:
    config = collection_config(options, policy)
    if bundle_formats is not None:
        if len(set(bundle_formats)) != len(bundle_formats):
            raise InvalidInputError("Bundle formats must be distinct.", "input")
        exporters = prepare_exports(bundle_formats or (_resolve_output_format(options, config),), config, options.document_created)
    elif isinstance(options, DirectoryOptions):
        exporters = prepare_exports(options.formats, config, options.document_created)
    else:
        name = _resolve_output_format(options, config)
        exporters = {name: prepare_exporter(name, config, options.document_created)}
    if options.fail_on and options.warnings is not None:
        raise InvalidInputError("Use either --fail-on or --warnings.", "input")
    if not set(options.fail_on).issubset(WARNING_CODES):
        raise InvalidInputError("Unknown warning code for --fail-on.", "input")
    fail_all = not options.fail_on and _resolve_warning_policy(options, config) == "fail"
    return PreparedRun(config, exporters, fail_all, frozenset(options.fail_on))


def check_project(options: InputOptions, *, explain: bool = False) -> dict[str, object]:
    policy = PathPolicy(options.model_directory)
    run = _prepare(options, policy)
    result = check_inputs(run.config, policy, explain=explain)
    failed = run.fails(result.warnings)
    status = "ready-with-warnings" if result.warnings else "ready"
    payload = {
        "schema_version": "ai-bom-check/v1",
        "status": "failed" if failed else status,
        "exit_code": ExitCode.WARNING_POLICY_FAILED if failed else ExitCode.SUCCESS,
        "config": policy.relative_to_root(run.config.path) if run.config.path else None,
        "format": next(iter(run.exporters)),
        "artifact_count": result.artifact_count,
        "estimated_hash_bytes": result.estimated_hash_bytes,
        "artifacts_hashed": False,
        "bom_validated": False,
        "dependency_file_count": result.dependency_file_count,
        "dependency_package_count": result.dependency_package_count,
        "reference_counts": result.reference_counts,
        "warning_count": len(result.warnings),
        "warnings_by_code": dict(Counter(item.code for item in result.warnings)),
        "warnings": [item.to_json() for item in result.warnings],
    }
    if run.config.graph or explain:
        from ai_bom_generator.bundle.store import decision
        graph = run.config.graph or {"models": [{"id": "root"}]}
        payload.update(schema_version="ai-bom-check/v2", subjects=[m["id"] for m in graph["models"]],
                       relationship_count=len(graph.get("relationships", [])),
                       policy=decision(result.warnings, run.fail_all, run.fail_on))
    if result.explanation is not None:
        payload["reference_counts"]["model"] = len(result.explanation["models"])
        payload.update(schema_version="ai-bom-check/v3", explanation=result.explanation)
    return Redactor("strict").redact_json(payload)


def generate_bundle(options, root, formats, redaction, hash_workers, *, cache=None):
    from ai_bom_generator.bundle.graph import assemble
    from ai_bom_generator.bundle.store import decision, publish

    policy = PathPolicy(options.model_directory)
    if root.is_symlink() or policy.is_inside_root(root.resolve()) or policy.root.is_relative_to(root.resolve()):
        raise InvalidInputError("Model and bundle directories must be disjoint. Do not use a bundle symlink.", "output")
    policy.validate_output_file(root / "manifest.json", "Bundle")
    run = _prepare(options, policy, formats)
    redactor = Redactor(redaction)
    evidence = collect_evidence(run.config, policy, redactor, hash_workers=hash_workers)
    parts, views = assemble(run.config, evidence, redactor)
    exports = {}
    for subject, view in views.items():
        if cache is None:
            for name, export in run.exporters.items():
                exports[subject, name] = export(view, redactor)
        else:
            exports.update(cache.project_subject(subject, view, run, options.document_created, redactor))
    warnings = dict(build_warning_report(evidence, redactor), schema_version="2")
    return publish(root, parts, exports, warnings, decision(evidence.warnings, run.fail_all, run.fail_on))


def generate_bom(options: GenerateBomOptions | DirectoryOptions) -> int:
    start = time.perf_counter()
    policy = PathPolicy(options.model_directory)
    if isinstance(options, DirectoryOptions):
        paths = options.destinations(policy)
    else:
        paths = policy.validate_outputs(
            bom=options.output, warning_report=options.warning_report,
            summary=options.summary, manifest=options.manifest,
        )
    redactor = Redactor(options.redaction)
    run = _prepare(options, policy)
    if run.config.graph:
        raise InvalidInputError("Config v2 requires generate --bundle.", "input")
    evidence = collect_evidence(run.config, policy, redactor, hash_workers=options.hash_workers)
    return _publish_legacy(options, paths, run, evidence, redactor, start)


def _publish_legacy(options, paths, run, evidence, redactor, start):
    """Adapt single and multi-file exports to v1/v2 summaries and manifests."""
    bom_paths = {}
    output_items = []
    for name, export in run.exporters.items():
        role = f"bom:{name}" if isinstance(options, DirectoryOptions) else "bom"
        bom_paths[name] = paths[role]
        output_items.append((role, paths[role], export(evidence, redactor)))

    warning_report = build_warning_report(evidence, redactor)
    warning_policy_failed = run.fails(evidence.warnings)
    summary = build_summary(
        evidence=evidence,
        bom_paths=bom_paths,
        warning_report_path=paths["warning_report"],
        elapsed_ms=int((time.perf_counter() - start) * 1000),
        warning_policy_failed=warning_policy_failed,
        redactor=redactor,
    )
    output_items.append(("warning_report", paths["warning_report"], warning_report))
    if "summary" in paths:
        output_items.append(("summary", paths["summary"], summary))
    write_json_output_set(output_items, paths["manifest"])

    if isinstance(options, GenerateBomOptions) and options.summary_stdout:
        import sys

        write_json_stream(sys.stdout, summary)

    return ExitCode.WARNING_POLICY_FAILED if warning_policy_failed else ExitCode.SUCCESS


def _resolve_output_format(options: InputOptions, config: LoadedConfig) -> str:
    if options.output_format is not None:
        return options.output_format

    output = config.get_table("output")
    configured = output.get("format", DEFAULT_FORMAT)
    if not isinstance(configured, str):
        raise InvalidInputError("[output].format must be a string.", "config")
    return configured


def _resolve_warning_policy(options: InputOptions, config: LoadedConfig) -> str:
    if options.warnings is not None:
        return options.warnings

    warning_policy = config.get_table("warning_policy")
    configured = warning_policy.get("missing_metadata", "warn")
    if not isinstance(configured, str):
        raise InvalidInputError("[warning_policy].missing_metadata must be a string.", "config")
    if configured == "warn":
        return "allow"
    if configured == "fail":
        return "fail"
    raise InvalidInputError("[warning_policy].missing_metadata must be warn or fail.", "config")
