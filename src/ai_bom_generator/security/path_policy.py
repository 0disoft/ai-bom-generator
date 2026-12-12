# llmnav/1 module
# id=aibom.security.path-policy
# role=Resolve trusted in-root inputs and reject unsafe symlinks, traversal patterns, and output destinations inside the target project.
# owns=target root containment|input path validation|output path validation
# excludes=file content parsing|output writing
# search=validate target path|reject symlink input|output outside model directory
# invariant=Referenced inputs cannot escape the resolved target root and generated outputs cannot be placed inside that root.
# stability=architecture
# /llmnav
from __future__ import annotations

from pathlib import Path, PurePosixPath, PureWindowsPath

from ai_bom_generator.errors import InvalidInputError


class OutputDirectoryError(InvalidInputError):
    """The Action treats an existing output directory as a cleanup failure."""


class PathPolicy:
    def __init__(self, target_root: Path) -> None:
        try:
            self.root = target_root.resolve(strict=True)
        except (OSError, RuntimeError) as exc:
            raise InvalidInputError(f"Cannot resolve target model directory: {target_root}", "input") from exc
        if not self.root.is_dir():
            raise InvalidInputError(f"Target model directory is not a directory: {target_root}", "input")

    def resolve_existing_file(self, candidate: Path | str, required: bool) -> Path:
        raw = Path(candidate)
        path = raw if raw.is_absolute() else self.root / raw
        if path.is_symlink():
            raise InvalidInputError(f"Symlink file is not allowed by default: {candidate}", "input")
        try:
            resolved = path.resolve(strict=True)
        except FileNotFoundError as exc:
            qualifier = "Required" if required else "Referenced"
            raise InvalidInputError(f"{qualifier} file does not exist: {candidate}", "input") from exc

        self.ensure_inside_root(resolved)
        if not resolved.is_file():
            raise InvalidInputError(f"Expected a file: {candidate}", "input")
        return resolved

    def resolve_output_file(self, candidate: Path | str) -> Path:
        raw = Path(candidate)
        path = raw if raw.is_absolute() else Path.cwd() / raw
        return path.resolve(strict=False)

    def validate_output_file(self, candidate: Path | str, label: str) -> Path:
        raw = Path(candidate)
        path = raw if raw.is_absolute() else Path.cwd() / raw
        if path.is_symlink():
            raise InvalidInputError(f"{label} output path must not be a symlink: {candidate}", "input")
        if path.exists() and path.is_dir():
            raise OutputDirectoryError(f"{label} output path must be a file path, not a directory: {candidate}", "input")
        if path.exists() and not path.is_file():
            raise InvalidInputError(f"{label} output must be a regular file: {candidate}", "input")
        for parent in path.parents:
            if parent.is_dir():
                break
            if parent.exists() or parent.is_symlink():
                raise InvalidInputError(f"{label} output parent path must be a directory: {parent}", "input")
        resolved = path.resolve(strict=False)
        if self.is_inside_root(resolved):
            raise InvalidInputError(f"{label} output path must be outside target model directory: {candidate}", "input")
        return resolved

    def validate_outputs(
        self, *, bom: Path | None, warning_report: Path | None, summary: Path | None,
        manifest: Path | None, error_report: Path | None = None,
        additional_boms: dict[str, Path] | None = None,
    ) -> dict[str, Path]:
        """Validate the entire destination set before any caller mutates it."""
        destinations: dict[str, Path] = {}
        for role, label, candidate in (
            ("bom", "BOM", bom),
            *((f"bom:{name}", "BOM", path) for name, path in (additional_boms or {}).items()),
            ("warning_report", "Warning report", warning_report),
            ("summary", "Summary", summary),
            ("manifest", "Generation manifest", manifest),
            ("error_report", "Error report", error_report),
        ):
            if candidate is None:
                continue
            path = self.validate_output_file(candidate, label)
            for previous, other in destinations.items():
                if path == other and role != "error_report":
                    raise InvalidInputError(
                        f"Output paths must be distinct; {role} and {previous} both resolve to {path}", "input"
                    )
                if path.is_relative_to(other) or other.is_relative_to(path):
                    raise InvalidInputError(
                        f"Output paths must not overlap; {role} resolves to {path} and {previous} resolves to {other}",
                        "input",
                    )
            destinations[role] = path
        return destinations

    def validate_relative_glob(self, pattern: str, label: str) -> str:
        if not pattern:
            raise InvalidInputError(f"{label} glob pattern must not be empty.", "config")
        posix = PurePosixPath(pattern)
        windows = PureWindowsPath(pattern)
        if posix.is_absolute() or windows.is_absolute() or posix.anchor or windows.drive or windows.root:
            raise InvalidInputError(f"{label} glob pattern must be relative to the target root: {pattern}", "config")
        if ".." in posix.parts or ".." in windows.parts:
            raise InvalidInputError(f"{label} glob pattern must not contain parent traversal: {pattern}", "config")
        return pattern

    def ensure_inside_root(self, resolved: Path) -> None:
        try:
            resolved.relative_to(self.root)
        except ValueError as exc:
            raise InvalidInputError(f"Path escapes target root: {resolved}", "input") from exc

    def is_inside_root(self, resolved: Path) -> bool:
        try:
            resolved.relative_to(self.root)
        except ValueError:
            return False
        return True

    def relative_to_root(self, resolved: Path) -> str:
        self.ensure_inside_root(resolved)
        return resolved.relative_to(self.root).as_posix()
