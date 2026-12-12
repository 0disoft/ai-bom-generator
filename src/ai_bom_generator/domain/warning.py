from __future__ import annotations

from dataclasses import dataclass

from ai_bom_generator.domain.source_location import SourceLocation


WARNING_CODES = (
    "ARTIFACT_MATCH_LIMIT_EXCEEDED",
    "ARTIFACT_SIZE_LIMIT_EXCEEDED",
    "ARTIFACT_TOTAL_SIZE_LIMIT_EXCEEDED",
    "ARTIFACT_TRAVERSAL_LIMIT_EXCEEDED",
    "DEPENDENCY_FILE_LIMIT_EXCEEDED",
    "DEPENDENCY_PARSE_FAILED",
    "DEPENDENCY_PARSE_PARTIAL",
    "DEPENDENCY_RUN_LIMIT_EXCEEDED",
    "EMPTY_MODEL_METADATA",
    "GIT_HEAD_UNREADABLE",
    "GIT_HEAD_UNSUPPORTED",
    "GIT_REF_UNRESOLVED",
    "MISSING_ARTIFACT",
    "MISSING_ARTIFACT_SELECTION",
    "MISSING_DATASET_LICENSE",
    "MISSING_EVALS_REFERENCE_FILE",
    "MISSING_MODEL_METADATA",
    "MISSING_PROMPTS_REFERENCE_FILE",
    "MISSING_TRAINING_REFERENCE_FILE",
    "MODEL_METADATA_CONFLICT",
    "MODEL_METADATA_INVALID",
    "MODEL_METADATA_LIMIT_EXCEEDED",
    "REDACTION_DISABLED",
    "SENSITIVE_CONFIG_KEY",
    "SHARD_DUPLICATE",
    "SHARD_INDEX_INVALID",
    "SHARD_MISSING",
    "SHARD_UNSELECTED",
    "SKIPPED_GIT_SYMLINK",
    "SKIPPED_SYMLINK",
    "UNSUPPORTED_CONFIG_FIELD",
    "UNSUPPORTED_DEPENDENCY_FORMAT",
    "UNSUPPORTED_GIT_METADATA_FILE",
)


@dataclass(frozen=True, order=True)
class Warning:
    code: str
    severity: str
    object_kind: str
    object_id: str
    message: str
    source: SourceLocation | None = None
    remediation: str | None = None

    def to_json(self) -> dict[str, object]:
        data: dict[str, object] = {
            "code": self.code,
            "severity": self.severity,
            "object_kind": self.object_kind,
            "object_id": self.object_id,
            "message": self.message,
        }
        if self.source:
            data["source"] = self.source.to_json()
        if self.remediation:
            data["remediation"] = self.remediation
        return data
