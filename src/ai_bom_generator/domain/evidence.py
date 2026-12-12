from __future__ import annotations

from dataclasses import dataclass, field

from ai_bom_generator.domain.artifact import ModelArtifact, Ownership
from ai_bom_generator.domain.dependency import DependencyPackage
from ai_bom_generator.domain.generation import GenerationMarkerEvidence
from ai_bom_generator.domain.model_claim import ModelClaim
from ai_bom_generator.domain.reference import DeclaredReference
from ai_bom_generator.domain.warning import Warning


@dataclass(frozen=True)
class NormalizedEvidence:
    target_root: str
    generation_marker: GenerationMarkerEvidence | None
    model_metadata: tuple[DeclaredReference, ...]
    artifacts: tuple[ModelArtifact, ...]
    dependencies: tuple[DeclaredReference, ...]
    dependency_packages: tuple[DependencyPackage, ...]
    datasets: tuple[DeclaredReference, ...]
    prompts: tuple[DeclaredReference, ...]
    evals: tuple[DeclaredReference, ...]
    training: tuple[DeclaredReference, ...]
    git: tuple[DeclaredReference, ...]
    warnings: tuple[Warning, ...]
    model_claims: tuple[ModelClaim, ...] = ()
    ownership: Ownership = field(default_factory=dict, repr=False, compare=False)

    @property
    def warning_count(self) -> int:
        return len(self.warnings)

    @property
    def completeness_status(self) -> str:
        if not self.model_metadata and not self.artifacts:
            return "empty"
        if self.warnings:
            return "partial"
        return "complete"
