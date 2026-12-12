from __future__ import annotations

from pathlib import Path

from ai_bom_generator import __version__
from ai_bom_generator.domain.evidence import NormalizedEvidence
from ai_bom_generator.errors import ExitCode, ExporterError
from ai_bom_generator.security import Redactor


def build_summary(
    evidence: NormalizedEvidence,
    bom_paths: dict[str, Path],
    warning_report_path: Path,
    elapsed_ms: int,
    warning_policy_failed: bool,
    redactor: Redactor,
) -> dict[str, object]:
    status = "success"
    if warning_policy_failed:
        status = "failed"
    elif evidence.warning_count:
        status = "success-with-warnings"

    payload = {
        "schema_version": "2" if len(bom_paths) > 1 else "1",
        "tool": {"name": "ai-bom-generator", "version": __version__},
        "status": status,
        "warning_report_path": warning_report_path.as_posix(),
        "hash_algorithm": "sha256",
        "artifact_count": len(evidence.artifacts),
        "warning_count": evidence.warning_count,
        "completeness_status": evidence.completeness_status,
        "warnings": [warning.to_json() for warning in evidence.warnings],
        "elapsed_ms": elapsed_ms,
        "exit_code": ExitCode.WARNING_POLICY_FAILED if warning_policy_failed else ExitCode.SUCCESS,
    }
    if len(bom_paths) == 1:
        name, path = next(iter(bom_paths.items()))
        payload.update(format=name, bom_path=path.as_posix())
    else:
        payload["bom_paths"] = {name: path.as_posix() for name, path in bom_paths.items()}
    redacted = redactor.redact_json(payload)
    if not isinstance(redacted, dict):
        raise ExporterError("Summary redaction returned an invalid JSON object.", "summary")
    return redacted
