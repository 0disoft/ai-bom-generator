from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import uuid

# This wrapper runs before uv installs dependencies. Only import stdlib-only
# modules from the Action checkout, never from the caller's workspace.
if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from ai_bom_generator.errors import InvalidInputError
from ai_bom_generator.review.io import DETAIL_POLICIES, POLICIES, ReviewError, manifest_entries, read_json
from ai_bom_generator.security import PathPolicy, Redactor
from ai_bom_generator.security.path_policy import OutputDirectoryError


def main() -> int:
    action_root = _path_env("GITHUB_ACTION_PATH", Path(__file__).resolve().parents[1])
    workspace = _path_env("GITHUB_WORKSPACE", Path.cwd())
    runner_temp = _path_env("RUNNER_TEMP", Path(tempfile.gettempdir()))
    model_directory = _required_input("INPUT_MODEL_DIRECTORY")
    command = [
        "uv",
        "run",
        "--project",
        str(action_root),
        "--locked",
        "--python",
        "3.12",
        "ai-bom",
    ]
    env = os.environ.copy()
    env["UV_PROJECT_ENVIRONMENT"] = str(runner_temp / "ai-bom-generator-venv")
    env["UV_CACHE_DIR"] = str(runner_temp / "ai-bom-generator-uv-cache")
    default_output_dir = runner_temp / "ai-bom-generator" / uuid.uuid4().hex
    try:
        policy = PathPolicy(workspace / model_directory)
        bundle = _input_value("INPUT_BUNDLE", "")
        legacy = any(_input_value("INPUT_" + k, "") for k in ("OUTPUT", "SUMMARY", "WARNING_REPORT", "MANIFEST"))
        if bundle and not (legacy and bundle == "auto"):
            if legacy:
                raise InvalidInputError("Bundle cannot be combined with legacy outputs.")
            root = default_output_dir if bundle == "auto" else workspace / bundle
            return _bundle(command, env, workspace, root, model_directory, policy)
        if _input_value("INPUT_REPORT_FORMAT", ""):
            raise InvalidInputError("Review reports require a bundle.")
        if _input_value("INPUT_POLICY", "") or _input_value("INPUT_FAIL_ON_UNKNOWN", "false") != "false":
            raise InvalidInputError("Evidence rules require a bundle.")
        paths = policy.validate_outputs(
            bom=_input_path("INPUT_OUTPUT", default_output_dir / "bom.cdx.json", workspace),
            warning_report=_input_path("INPUT_WARNING_REPORT", default_output_dir / "warnings.json", workspace),
            summary=_input_path("INPUT_SUMMARY", default_output_dir / "summary.json", workspace),
            manifest=_input_path("INPUT_MANIFEST", default_output_dir / "output-manifest.json", workspace),
            error_report=_input_path("INPUT_ERROR_REPORT", default_output_dir / "error.json", workspace),
        )
        baseline = _input_value("INPUT_BASELINE", "")
        selection = _input_value("INPUT_FAIL_ON_CHANGE", "")
        policies = [item.strip() for item in selection.split(",")] if selection else []
        if policies and (not baseline or not set(policies) <= set(POLICIES)):
            raise InvalidInputError("fail-on-change requires a baseline and valid policies.")
        if baseline:
            candidate = workspace / baseline
            if candidate.is_symlink() or not candidate.is_file():
                raise InvalidInputError("The baseline must be a local regular file.")
            baseline = candidate.resolve()
            if any(path == baseline or (path.exists() and path.samefile(baseline)) for path in paths.values()):
                raise InvalidInputError("The baseline must be distinct from all generated outputs.")
        _remove_stale_action_outputs(tuple(paths.values()))
    except (OutputDirectoryError, OSError) as exc:
        print("Could not remove a stale AI-BOM output:", Redactor("strict").redact_text(str(exc)), file=sys.stderr)
        _write_basic_outputs(exit_code=70)
        return 70
    except (InvalidInputError, RuntimeError) as exc:
        print("Invalid AI-BOM path:", Redactor("strict").redact_text(str(exc)), file=sys.stderr)
        _write_basic_outputs(exit_code=20)
        return 20

    output = paths["bom"]
    warning_report = paths["warning_report"]
    summary = paths["summary"]
    manifest = paths["manifest"]
    error_report = paths["error_report"]

    args = [
        *command,
        "generate",
        model_directory,
    ]
    config = os.environ.get("INPUT_CONFIG", "").strip()
    if config:
        args.extend(["--config", config])
    output_format = os.environ.get("INPUT_FORMAT", "").strip()
    if output_format:
        args.extend(["--format", output_format])
    args.extend(
        [
            "--output",
            str(output),
            "--warning-report",
            str(warning_report),
            "--summary",
            str(summary),
            "--manifest",
            str(manifest),
            "--error-report",
            str(error_report),
        ]
    )
    warnings = os.environ.get("INPUT_WARNINGS", "").strip()
    if warnings:
        args.extend(["--warnings", warnings])
    args.extend(["--redaction", _input_value("INPUT_REDACTION", "strict")])

    try:
        result = subprocess.run(args, cwd=workspace, env=env)
    except OSError as exc:
        reason = exc.strerror or type(exc).__name__
        print(f"Could not start uv for AI-BOM generation: {reason}", file=sys.stderr)
        _write_basic_outputs(exit_code=70)
        return 70
    code = result.returncode
    comparison = {}
    if baseline and code in (0, 10):
        try:
            if not _read_verified_summary(output, warning_report, summary, manifest):
                raise ValueError
            flags = [arg for policy in policies for arg in ("--fail-on-change", policy)]
            diff = subprocess.run(
                [*command, "diff", str(baseline), str(output), "--json", *flags],
                cwd=workspace, env=env, stdout=subprocess.PIPE,
            )
            if diff.returncode not in (0, 10):
                raise ValueError
            report = json.loads(diff.stdout)
            comparison = _comparison_outputs(report)
            code = code or diff.returncode
        except (ValueError, OSError, KeyError, TypeError):
            print("AI-BOM baseline comparison failed. Check the local BOMs and formats.", file=sys.stderr)
            comparison = {"comparison-status": "failed"}
            code = 20
    return _write_outputs(output, warning_report, summary, manifest, error_report, code, comparison)


def _bundle(command, env, workspace, root, model_directory, policy):
    if root.is_symlink():
        raise InvalidInputError("Bundle cannot be a symlink.")
    root = root.resolve()
    policy.validate_output_file(root / "manifest.json", "Bundle")
    baseline = _input_value("INPUT_BASELINE", "")
    selection = _input_value("INPUT_FAIL_ON_CHANGE", "")
    policies = [name.strip() for name in selection.split(",")] if selection else []
    fmt = _input_value("INPUT_REPORT_FORMAT", "")
    extensions = {"markdown": "md", "junit": "xml", "html": "html"}
    if fmt and fmt not in extensions:
        raise InvalidInputError("Choose html, markdown or junit for a bundle review.")
    destination = _path_env("RUNNER_TEMP", Path(tempfile.gettempdir())) / "ai-bom-reviews" / uuid.uuid4().hex
    summary_path = os.environ.get("GITHUB_STEP_SUMMARY")
    step = destination / "step.md"
    artifact = destination / ("report." + extensions[fmt]) if fmt else None
    rule_file = _input_value("INPUT_POLICY", "")
    strict = _input_value("INPUT_FAIL_ON_UNKNOWN", "false")
    if strict not in ("true", "false") or (strict == "true" and not rule_file):
        raise InvalidInputError("Use fail-on-unknown with a policy.")
    if rule_file:
        rules = workspace / rule_file
        error = _input_value("INPUT_ERROR_REPORT", "")
        if (rules.is_symlink() or not rules.is_file() or rules.resolve().is_relative_to(root)
                or (error and (workspace / error).resolve() == rules.resolve())):
            raise InvalidInputError("Use a distinct regular policy file.")
    if policies and (not baseline or not set(policies) <= set(POLICIES + DETAIL_POLICIES)):
        raise InvalidInputError("Invalid bundle comparison policy.")
    if baseline:
        prior = workspace / baseline
        if (prior.is_symlink() or not prior.is_dir() or root.is_relative_to(prior.resolve())
                or prior.resolve().is_relative_to(root)):
            raise InvalidInputError("Use a distinct baseline bundle directory.")
    args = [*command, "generate", model_directory, "--bundle", str(root)]
    for option in ("config", "warnings", "redaction", "error-report"):
        if value := _input_value("INPUT_" + option.upper().replace("-", "_"), ""):
            if option == "error-report" and baseline and (workspace / value).resolve().is_relative_to(prior.resolve()):
                raise InvalidInputError("Error report overlaps baseline.")
            args.extend(["--" + option, value])
    if formats := _input_value("INPUT_FORMAT", ""):
        for export_name in formats.split(","):
            args.extend(["--format", export_name.strip()])

    def run(arguments):
        return subprocess.run(arguments, cwd=workspace, env=env, stdout=subprocess.PIPE)

    try:
        generation = run(args)
        code = generation.returncode
        if code not in (0, 10):
            _write_basic_outputs(code)
            return code
        flags = [arg for name in policies for arg in ("--fail-on-change", name)]
        if baseline:
            flags.extend(["--baseline", str(prior)])
        if set(policies).intersection(DETAIL_POLICIES):
            flags.extend(["--detailed", "--impact"])
        if rule_file:
            flags.extend(["--policy", str(rules), "--explain"])
        if strict == "true":
            flags.append("--fail-on-unknown")
        if artifact:
            flags.extend(["--report-format", fmt, "--report-output", str(artifact)])
        if summary_path:
            flags.extend(["--step-summary-output", str(step)])
        result = run([*command, "review", str(root), "--json", *flags])
        report = json.loads(result.stdout)
        if result.returncode == 20 and report.get("role") in ("baseline", "policy"):
            field = "evidence-policy-status" if rule_file else "comparison-status"
            _append_github_outputs({"exit-code": "20", field: "failed"})
            return 20
        if result.returncode not in (0, 10) or report["exit_code"] != result.returncode:
            raise ValueError
        verified = report["verification"]
        summary = verified["summary"]
        if verified["status"] != "verified" or summary != json.loads(generation.stdout) or summary["exit_code"] != code:
            raise ValueError
        exports = [dict(item, path=(root / item["path"]).as_posix()) for item in summary["exports"]]
        pairs = {"bundle-path": root.as_posix(), "evidence-id": verified["evidence_id"],
                 "manifest-path": (root / "manifest.json").as_posix(),
                 "warning-report-path": (root / "reports/warnings.json").as_posix(),
                 "summary-path": (root / "reports/summary.json").as_posix(),
                 "warning-count": str(summary["warning_count"]), "status": summary["generation"],
                 "policy-decision": summary["policy"]["decision"], "bom-paths": json.dumps(exports)}
        if len(exports) == 1:
            pairs.update({"bom-path": exports[0]["path"], "format": exports[0]["format"]})
        if rule_file:
            decision = report["policy"]
            status = decision["status"]
            if (status not in ("allowed", "unknown", "blocked") or decision["evidence_id"] != verified["evidence_id"]
                    or decision["exit_code"] != (10 if status == "blocked" else 0)):
                raise ValueError
            pairs["evidence-policy-status"] = status
            code = code or decision["exit_code"]
        if baseline:
            comparison = report["comparison"]
            if comparison["exit_code"] != (10 if comparison["status"] == "blocked" else 0):
                raise ValueError
            if rule_file and comparison["previous"] != decision["baseline"]:
                raise ValueError
            if comparison["current"] != verified["evidence_id"]:
                raise ValueError
            pairs.update(_comparison_outputs(comparison))
            code = code or comparison["exit_code"]
        if code != result.returncode or report["status"] != ("blocked" if code else "passed"):
            raise ValueError
        if artifact:
            if not artifact.is_file() or artifact.is_symlink():
                raise ValueError
            pairs["report-path"] = artifact.as_posix()
        if summary_path:
            with Path(summary_path).open("a", encoding="utf-8") as stream:
                stream.write("\n" + step.read_text(encoding="utf-8"))
        _append_github_outputs({**pairs, "exit-code": str(code)})
        return code
    except (ValueError, KeyError, TypeError, OSError):
        print("AI-BOM bundle execution or verification failed.", file=sys.stderr)
        _write_basic_outputs(70)
        return 70


def _comparison_outputs(report: dict) -> dict[str, str]:
    status = report["status"]
    if status not in ("unchanged", "changed", "blocked"):
        raise ValueError
    if report.get("schema_version") in ("ai-bom-diff-detailed/v1", "ai-bom-diff-detailed/v2"):
        keys = ("added", "removed", "changed", *DETAIL_POLICIES)
        if report["counts"].keys() - set(keys):
            raise ValueError
        counts = {key: int(report["counts"].get(key, 0)) for key in keys}
    else:
        counts = {key: int(report["counts"][key]) for key in ("added", "removed", "updated", "changed", "lost")}
    if summary := os.environ.get("GITHUB_STEP_SUMMARY"):
        with Path(summary).open("a", encoding="utf-8") as stream:
            stream.write(f"## AI-BOM comparison ({status})\n\n| Change | Count |\n| --- | ---: |\n")
            for key, count in counts.items():
                stream.write(f"| {key} | {count} |\n")
    return {"change-count": str(sum(counts.values())), "comparison-status": status}


def _required_input(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        _write_basic_outputs(exit_code=20)
        print(f"{name} is required.", file=sys.stderr)
        raise SystemExit(20)
    return value


def _input_value(name: str, default: str) -> str:
    return os.environ.get(name, "").strip() or default


def _input_path(name: str, default: Path, base: Path) -> Path:
    value = os.environ.get(name, "").strip()
    candidate = Path(value) if value else default
    return candidate if candidate.is_absolute() else base / candidate


def _path_env(name: str, default: Path) -> Path:
    value = os.environ.get(name, "").strip()
    return _resolve_path(Path(value) if value else default, Path.cwd())


def _resolve_path(candidate: Path, base: Path) -> Path:
    path = candidate if candidate.is_absolute() else base / candidate
    return path.resolve(strict=False)


def _remove_stale_action_outputs(paths: tuple[Path, ...]) -> None:
    for path in paths:
        path.unlink(missing_ok=True)


def _write_outputs(
    output: Path,
    warning_report: Path,
    summary: Path,
    manifest: Path,
    error_report: Path,
    exit_code: int,
    comparison: dict[str, str] | None = None,
) -> int:
    pairs = {
        "bom-path": output.as_posix(),
        "warning-report-path": warning_report.as_posix(),
        "summary-path": summary.as_posix(),
        "manifest-path": manifest.as_posix(),
        "error-report-path": error_report.as_posix(),
        "exit-code": str(exit_code),
    }
    pairs.update(comparison or {})
    payload = (
        _read_verified_summary(output, warning_report, summary, manifest)
        if exit_code in {0, 10}
        else {}
    )
    if exit_code in (0, 10) and not payload:
        print("AI-BOM output verification failed: no matching committed report set.", file=sys.stderr)
        _write_basic_outputs(exit_code=70)
        return 70
    if payload:
        pairs.update(
            {
                "warning-count": str(payload.get("warning_count", "")),
                "status": str(payload.get("status", "")),
                "completeness-status": str(payload.get("completeness_status", "")),
                "format": str(payload.get("format", "")),
            }
        )
    error_payload = _read_verified_error_report(error_report, exit_code)
    if error_payload:
        error = error_payload.get("error")
        if isinstance(error, dict):
            pairs.update(
                {
                    "error-code": str(error.get("code", "")),
                    "error-stage": str(error.get("stage", "")),
                }
            )
    _append_github_outputs(pairs)
    return exit_code


def _read_verified_error_report(path: Path, exit_code: int) -> dict[str, object]:
    if exit_code in {0, 10}:
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    if not isinstance(payload, dict):
        return {}
    if payload.get("schema_version") != "ai-bom-error-report/v1":
        return {}
    if payload.get("status") != "failed" or payload.get("exit_code") != exit_code:
        return {}
    return payload


def _read_verified_summary(
    output: Path,
    warning_report: Path,
    summary: Path,
    manifest: Path,
) -> dict[str, object]:
    expected = {"bom": output, "warning_report": warning_report, "summary": summary}
    try:
        data = read_json(manifest, "manifest")
        entries = manifest_entries(data)
        if data["schema_version"] != "ai-bom-output-manifest/v1" or entries.keys() != expected.keys():
            return {}
        for role, path in expected.items():
            if entries[role]["path"] != path.as_posix():
                return {}
            payload = read_json(path, role, entries[role])
            if role == "summary":
                return payload
    except (ReviewError, OSError, RecursionError):
        return {}
    return {}


def _write_basic_outputs(exit_code: int) -> None:
    _append_github_outputs({"exit-code": str(exit_code)})


def _append_github_outputs(pairs: dict[str, str]) -> None:
    github_output = os.environ.get("GITHUB_OUTPUT", "").strip()
    if not github_output:
        return
    with Path(github_output).open("a", encoding="utf-8", newline="\n") as handle:
        for key, value in pairs.items():
            delimiter = _output_delimiter(key, value)
            handle.write(f"{key}<<{delimiter}\n{value}\n{delimiter}\n")


def _output_delimiter(key: str, value: str) -> str:
    base = f"AI_BOM_{key.replace('-', '_').upper()}_EOF"
    delimiter = base
    suffix = 1
    while delimiter in value:
        delimiter = f"{base}_{suffix}"
        suffix += 1
    return delimiter


if __name__ == "__main__":
    raise SystemExit(main())
