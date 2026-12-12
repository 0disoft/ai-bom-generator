"""Project only explicitly identified public registry packages."""
from urllib.parse import quote

from packaging.utils import InvalidName, canonicalize_name
from packaging.version import InvalidVersion, Version

from ai_bom_generator.domain.dependency import DependencyPackage
from ai_bom_generator.security import Redactor


def pypi_purl(package: DependencyPackage) -> str | None:
    source = package.package_source
    if source.source_type != "registry" or not package.version:
        return None
    if source.locator not in ("https://pypi.org/simple", "https://pypi.org/simple/"):
        return None
    if source.index and source.index.rstrip("/") != source.locator.rstrip("/"):
        return None
    try:
        name = canonicalize_name(package.name, validate=True)
        version = Version(package.version)
    except (InvalidName, InvalidVersion):
        return None
    if version.local or Redactor("strict").redact_text(name) != name:
        return None
    return f"pkg:pypi/{name}@{quote(str(version), safe='')}"
