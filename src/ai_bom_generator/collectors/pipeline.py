# llmnav/1 module
# id=aibom.evidence.pipeline
# role=Collect and normalize local model, artifact, dependency, reference, Git, warning, and generation-marker evidence.
# owns=evidence collection orchestration|reference normalization|evidence deduplication
# excludes=BOM format mapping|network enrichment
# search=collect normalized evidence|model project references|generation marker verification
# invariant=Collection remains local and returns deterministically sorted evidence without mutating the target model directory.
# stability=architecture
# /llmnav
from __future__ import annotations

from dataclasses import dataclass

from ai_bom_generator.collectors.artifacts import ArtifactEstimate, collect_artifacts, resolve_ownership
from ai_bom_generator.collectors.dependencies import collect_dependencies
from ai_bom_generator.collectors.generation_marker import (
    collect_initial_generation_marker,
    verify_final_generation_marker,
)
from ai_bom_generator.collectors.git import collect_git
from ai_bom_generator.collectors.model import collect_model
from ai_bom_generator.collectors.model_metadata import collect_model_claims
from ai_bom_generator.collectors.references import (
    collect_named_references,
    collect_path_references,
    ensure_unique_reference_ids,
)
from ai_bom_generator.config import LoadedConfig
from ai_bom_generator.config.graph import SECTIONS
from ai_bom_generator.config.sensitive_keys import sensitive_config_warnings
from ai_bom_generator.domain.evidence import NormalizedEvidence
from ai_bom_generator.domain.warning import Warning
from ai_bom_generator.security import PathPolicy, Redactor


@dataclass(frozen=True)
class InputCheck:
    artifact_count: int
    estimated_hash_bytes: int
    dependency_file_count: int
    dependency_package_count: int
    reference_counts: dict[str, int]
    warnings: tuple[Warning, ...]
    explanation: dict | None = None


def _explain(config, sizes, ownership, overlaps):
    graph = config.graph or {}
    models = {m["id"]: dict(id=m["id"], artifact_count=0, estimated_hash_bytes=0)
              for m in graph.get("models", [{"id": "root"}])}
    for path, members in ownership.items():
        for owner in {owner for owner, _ in members}:
            models[owner]["artifact_count"] += 1
            models[owner]["estimated_hash_bytes"] += sizes[path]
    linked = {edge[k] for edge in graph.get("relationships", []) for k in ("from", "to")}
    unlinked = []
    for section in SECTIONS:
        for i, row in enumerate((config.graph or config.data).get(section, [])):
            key = row["id"] if config.graph else f"{section}-{i}"
            if "owner" not in row and key not in linked:
                unlinked.append(key)
    return dict(models=list(models.values()), unlinked_references=sorted(unlinked), overlapping_patterns=overlaps)


def collect_evidence(config: LoadedConfig, policy: PathPolicy, redactor: Redactor, *, hash_workers: int = 1) -> NormalizedEvidence:
    result = _collect(config, policy, redactor, estimate=None, hash_workers=hash_workers)
    assert isinstance(result, NormalizedEvidence)
    return result


def check_inputs(config: LoadedConfig, policy: PathPolicy, *, explain: bool = False) -> InputCheck:
    result = _collect(config, policy, Redactor("strict"), estimate=ArtifactEstimate(), explain=explain)
    assert isinstance(result, InputCheck)
    return result


def _collect(
    config: LoadedConfig, policy: PathPolicy, redactor: Redactor, estimate: ArtifactEstimate | None, hash_workers: int = 1,
    explain: bool = False,
) -> NormalizedEvidence | InputCheck:
    initial_generation_marker = collect_initial_generation_marker(config, policy)
    warnings: list[Warning] = sensitive_config_warnings(config)
    if redactor.mode == "off":
        warnings.append(
            Warning(
                code="REDACTION_DISABLED",
                severity="warning",
                object_kind="run",
                object_id="redaction",
                message="Secret-shaped values will not be redacted because redaction mode is off.",
                remediation="Use --redaction strict unless unredacted output is required for local debugging.",
            )
        )
    model_metadata = collect_model(config, policy, warnings, redactor)
    artifacts = collect_artifacts(config, policy, warnings, estimate=estimate, hash_workers=hash_workers)
    paths = sorted(estimate.sizes) if estimate is not None else [item.path for item in artifacts]
    overlaps = [] if explain else None
    ownership = resolve_ownership(config, paths, overlaps)
    claims = collect_model_claims(
        config, policy, model_metadata, artifacts, estimate.header_paths if estimate is not None else None, warnings, ownership,
    )
    dependencies, dependency_packages = collect_dependencies(config, policy, warnings, redactor)
    datasets = collect_named_references("datasets", config, warnings, redactor)
    prompts = collect_path_references("prompts", config, policy, warnings, redactor, optional_paths=True)
    evals = collect_path_references("evals", config, policy, warnings, redactor, optional_paths=True)
    training = collect_path_references("training", config, policy, warnings, redactor, optional_paths=True)
    ensure_unique_reference_ids([*dependencies, *datasets, *prompts, *evals, *training])
    git = collect_git(policy, warnings)
    generation_marker = verify_final_generation_marker(config, policy, initial_generation_marker)

    unique_dependency_packages = {package.identity_key(): package for package in dependency_packages}
    if estimate is not None:
        return InputCheck(
            explanation=_explain(config, estimate.sizes, ownership, overlaps) if explain else None,
            artifact_count=estimate.count,
            estimated_hash_bytes=estimate.total_bytes,
            dependency_file_count=sum("path" in dict(ref.values) for ref in dependencies),
            dependency_package_count=len(unique_dependency_packages),
            reference_counts={
                "model": len(model_metadata), "datasets": len(datasets), "prompts": len(prompts),
                "evals": len(evals), "training": len(training), "git": len(git),
            },
            warnings=tuple(sorted(warnings)),
        )
    return NormalizedEvidence(
        target_root=policy.root.as_posix(),
        generation_marker=generation_marker,
        model_metadata=tuple(sorted(model_metadata)),
        model_claims=claims,
        ownership=ownership,
        artifacts=tuple(sorted(artifacts)),
        dependencies=tuple(sorted(dependencies)),
        dependency_packages=tuple(
            sorted(
                unique_dependency_packages.values(),
                key=lambda item: (item.source.path, item.name, item.version or "", item.requirement),
            )
        ),
        datasets=tuple(sorted(datasets)),
        prompts=tuple(sorted(prompts)),
        evals=tuple(sorted(evals)),
        training=tuple(sorted(training)),
        git=tuple(sorted(git)),
        warnings=tuple(sorted(warnings)),
    )
