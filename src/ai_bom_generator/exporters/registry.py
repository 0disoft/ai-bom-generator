"""Prepare all selected exporters before collecting evidence or hashing model files."""
from collections.abc import Callable
from dataclasses import dataclass
from functools import partial
from types import MappingProxyType

from ai_bom_generator.config import LoadedConfig
from ai_bom_generator.config.spdx_document import document_metadata
from ai_bom_generator.domain.evidence import NormalizedEvidence
from ai_bom_generator.errors import ExporterError, InvalidInputError
from ai_bom_generator.exporters import cyclonedx_json, spdx_ai, spdx_json
from ai_bom_generator.security import Redactor

Exporter = Callable[[NormalizedEvidence, Redactor], dict[str, object]]
Prepare = Callable[[LoadedConfig, str | None], Exporter]
DEFAULT_FORMAT = cyclonedx_json.SUPPORTED_FORMAT


def _plain(export: Exporter) -> Prepare:
    def prepare(config: LoadedConfig, created: str | None) -> Exporter:
        if created is not None:
            raise InvalidInputError(
                f"--document-created requires --format {spdx_json.SUPPORTED_FORMAT}.", "input"
            )
        return export

    return prepare


def _spdx_document(config: LoadedConfig, created: str | None) -> Exporter:
    metadata = document_metadata(config.get_table("spdx"), created)
    return partial(spdx_json.export_spdx_json, metadata=metadata)


@dataclass(frozen=True)
class ExportFormat:
    filename: str
    prepare: Prepare


EXPORTERS = MappingProxyType({
    DEFAULT_FORMAT: ExportFormat("bom.cdx.json", _plain(cyclonedx_json.export_cyclonedx_json)),
    spdx_ai.SUPPORTED_FORMAT: ExportFormat("bom.spdx-ai.json", _plain(spdx_ai.export_spdx_ai)),
    spdx_json.SUPPORTED_FORMAT: ExportFormat("bom.spdx.json", _spdx_document),
})


def export_format(name: str) -> ExportFormat:
    spec = EXPORTERS.get(name)
    if spec is None:
        raise ExporterError(f"Unsupported output format: {name}", "exporter")
    return spec


def prepare_exporter(name: str, config: LoadedConfig, created: str | None) -> Exporter:
    return export_format(name).prepare(config, created)


def prepare_exports(names: tuple[str, ...], config: LoadedConfig, created: str | None) -> dict[str, Exporter]:
    # The timestamp targets the compatible document only. If it is absent,
    # pass the override through so the plain exporter rejects it as usual.
    scoped = spdx_json.SUPPORTED_FORMAT in names
    return {
        name: prepare_exporter(name, config, created if not scoped or name == spdx_json.SUPPORTED_FORMAT else None)
        for name in names
    }
